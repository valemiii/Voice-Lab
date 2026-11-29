"""Almacenamiento de archivos del usuario.

Reglas: los originales nunca se modifican (solo se leen), los nombres internos son uuid
y nunca se sobrescriben, la base guarda rutas relativas + SHA-256, todo acceso pasa por
safe_path() y la limpieza solo actúa dentro de temp/.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from app.config import Settings

AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a"}
# Nombres que ffprobe da al contenedor real de cada extensión aceptada.
_EXPECTED_CONTAINERS = {
    ".wav": {"wav"},
    ".mp3": {"mp3"},
    ".flac": {"flac"},
    ".m4a": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
}
_COPY_CHUNK = 1024 * 1024
_FFPROBE_TIMEOUT_S = 30


class UnsafePathError(ValueError):
    """La ruta pedida saldría de la carpeta permitida."""


class AudioValidationError(ValueError):
    """El archivo no es un audio aceptado; el mensaje es apto para la usuaria."""


def safe_path(base: Path, *parts: str) -> Path:
    """Une `parts` a `base` garantizando que el resultado queda dentro de `base`.

    Rechaza rutas absolutas, unidades de Windows, '..', caracteres nulos y enlaces
    simbólicos que apunten fuera. `base` debe existir o ser una ruta absoluta.
    """
    root = base.resolve()
    relative = Path()
    for part in parts:
        if not isinstance(part, str) or not part or "\x00" in part:
            raise UnsafePathError("Ruta vacía o inválida")
        for flavour in (PureWindowsPath(part), PurePosixPath(part)):
            if flavour.is_absolute() or flavour.drive or flavour.anchor:
                raise UnsafePathError("No se permiten rutas absolutas")
            if ".." in flavour.parts:
                raise UnsafePathError("No se permite '..' en las rutas")
        relative = relative / part
    candidate = (root / relative).resolve()
    if candidate != root and not candidate.is_relative_to(root):
        raise UnsafePathError("La ruta sale de la carpeta de datos")
    return candidate


def to_relative(settings: Settings, path: Path) -> str:
    """Ruta relativa a la carpeta de datos, con '/', tal como se guarda en la base."""
    resolved = path.resolve()
    root = settings.data_dir.resolve()
    if not resolved.is_relative_to(root):
        raise UnsafePathError("El archivo no está dentro de la carpeta de datos")
    return resolved.relative_to(root).as_posix()


def from_relative(settings: Settings, relative: str) -> Path:
    return safe_path(settings.data_dir, *PurePosixPath(relative).parts)


@dataclass(frozen=True)
class StoredFile:
    path: Path
    relative_path: str
    sha256: str
    size_bytes: int


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_COPY_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def store_copy(settings: Settings, source: Path, *folder: str) -> StoredFile:
    """Copia `source` a `<datos>/<folder...>/<uuid><ext>` y calcula su SHA-256.

    El original se abre solo para lectura. El destino se crea en modo exclusivo, así que
    nunca se sobrescribe un archivo existente; dos archivos con el mismo nombre conviven.
    """
    target_dir = safe_path(settings.data_dir, *folder)
    target_dir.mkdir(parents=True, exist_ok=True)
    extension = source.suffix.lower()
    digest = hashlib.sha256()
    size = 0
    while True:
        target = target_dir / f"{uuid.uuid4().hex}{extension}"
        try:
            destination = target.open("xb")
        except FileExistsError:  # pragma: no cover - colisión de uuid4
            continue
        break
    try:
        with destination, source.open("rb") as original:
            while chunk := original.read(_COPY_CHUNK):
                digest.update(chunk)
                destination.write(chunk)
                size += len(chunk)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return StoredFile(target, to_relative(settings, target), digest.hexdigest(), size)


@dataclass(frozen=True)
class AudioProbe:
    container: str
    codec: str
    duration_seconds: float | None
    sample_rate: int | None
    channels: int | None
    size_bytes: int


def find_ffprobe() -> str | None:
    return os.getenv("VOICELAB_FFPROBE") or shutil.which("ffprobe")


def probe_audio(path: Path) -> AudioProbe:
    """Valida extensión y tipo real con ffprobe. No confía en el nombre del archivo."""
    extension = path.suffix.lower()
    if extension not in AUDIO_EXTENSIONS:
        raise AudioValidationError("Formato no admitido. Usa WAV, MP3, FLAC o M4A.")
    if not path.is_file():
        raise AudioValidationError("El archivo no existe.")
    size = path.stat().st_size
    if size == 0:
        raise AudioValidationError("El archivo está vacío.")
    ffprobe = find_ffprobe()
    if not ffprobe:
        raise AudioValidationError("No se encontró ffprobe; instala FFmpeg para analizar audio.")

    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True,
            timeout=_FFPROBE_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioValidationError("ffprobe tardó demasiado en analizar el archivo.") from exc
    if result.returncode != 0:
        raise AudioValidationError("El archivo está dañado o no es un audio válido.")
    try:
        info = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AudioValidationError("No se pudo leer el análisis de ffprobe.") from exc

    audio = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    if audio is None:
        raise AudioValidationError("El archivo no contiene una pista de audio.")
    containers = set(str(info.get("format", {}).get("format_name", "")).split(","))
    if not containers & _EXPECTED_CONTAINERS[extension]:
        raise AudioValidationError(
            f"El contenido no corresponde a la extensión {extension} (ffprobe detectó: {','.join(sorted(containers))})."
        )

    def _number(value, cast):
        try:
            return cast(value)
        except (TypeError, ValueError):
            return None

    duration = _number(info.get("format", {}).get("duration"), float) or _number(audio.get("duration"), float)
    return AudioProbe(
        container=",".join(sorted(containers)),
        codec=str(audio.get("codec_name", "")),
        duration_seconds=duration,
        sample_rate=_number(audio.get("sample_rate"), int),
        channels=_number(audio.get("channels"), int),
        size_bytes=size,
    )


def _is_link(entry: os.DirEntry) -> bool:
    if entry.is_symlink():
        return True
    attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))  # uniones de Windows


def _remove_entry(entry: os.DirEntry) -> None:
    """Borra una entrada sin seguir enlaces: un enlace se quita, su destino no se toca."""
    path = Path(entry.path)
    if _is_link(entry):
        # os.rmdir quita el enlace a carpeta (o la unión) sin entrar en el destino.
        os.rmdir(path) if entry.is_dir() else os.unlink(path)
    elif entry.is_dir(follow_symlinks=False):
        with os.scandir(path) as children:
            for child in list(children):
                _remove_entry(child)
        os.rmdir(path)
    else:
        os.unlink(path)


def _tree_size(directory: Path) -> int:
    total = 0
    with os.scandir(directory) as entries:
        for entry in entries:
            if _is_link(entry):
                continue
            if entry.is_dir(follow_symlinks=False):
                total += _tree_size(Path(entry.path))
            else:
                total += entry.stat(follow_symlinks=False).st_size
    return total


def temp_size_bytes(settings: Settings) -> int:
    temp_dir = safe_path(settings.data_dir, "temp")
    return _tree_size(temp_dir) if temp_dir.is_dir() else 0


def cleanup_temp(settings: Settings, older_than_seconds: float = 0) -> int:
    """Borra lo que hay en `<datos>/temp` con más de `older_than_seconds` de antigüedad.

    Devuelve cuántas entradas de primer nivel se quitaron. Nunca sale de temp/.
    """
    temp_dir = safe_path(settings.data_dir, "temp")
    if not temp_dir.is_dir() or temp_dir.is_symlink():
        return 0
    cutoff = time.time() - older_than_seconds
    removed = 0
    with os.scandir(temp_dir) as entries:
        for entry in list(entries):
            if entry.stat(follow_symlinks=False).st_mtime > cutoff:
                continue
            _remove_entry(entry)
            removed += 1
    return removed
