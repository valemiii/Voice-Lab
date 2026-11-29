import os
import shutil
import subprocess
import sys
import time

import pytest

from app.config import Settings, ensure_storage
from app.storage import (
    AudioValidationError,
    UnsafePathError,
    cleanup_temp,
    from_relative,
    probe_audio,
    safe_path,
    sha256_of,
    store_copy,
    temp_size_bytes,
)

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG or not shutil.which("ffprobe"), reason="FFmpeg no instalado")


@pytest.fixture
def settings(tmp_path):
    result = Settings(data_dir=(tmp_path / "datos").resolve())
    ensure_storage(result)
    return result


def make_audio(path, codec_args, seconds=1):
    subprocess.run(
        [FFMPEG, "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", *codec_args, str(path)],
        check=True,
    )
    return path


# --- safe_path ---------------------------------------------------------------


@pytest.mark.parametrize(
    "parts",
    [
        ("..",),
        ("datasets", "..", "..", "fuera.txt"),
        ("datasets/../../fuera.txt",),
        ("..\\..\\Windows",),
        ("C:\\Windows\\system32",),
        ("C:fuera",),
        ("/etc/passwd",),
        ("\\\\servidor\\recurso",),
        ("",),
        ("con\x00nulo",),
    ],
)
def test_safe_path_rejects_escapes(settings, parts):
    with pytest.raises(UnsafePathError):
        safe_path(settings.data_dir, *parts)


def test_safe_path_accepts_nested_paths(settings):
    assert safe_path(settings.data_dir, "datasets", "abc", "x.wav") == settings.data_dir / "datasets" / "abc" / "x.wav"
    assert from_relative(settings, "models/m.pth") == settings.data_dir / "models" / "m.pth"


@pytest.mark.skipif(sys.platform != "win32", reason="Uniones solo en Windows")
def test_safe_path_rejects_junction_that_points_outside(settings, tmp_path):
    outside = tmp_path / "fuera"
    outside.mkdir()
    link = settings.data_dir / "temp" / "union"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True)
    with pytest.raises(UnsafePathError):
        safe_path(settings.data_dir, "temp", "union", "x.txt")


# --- copias ------------------------------------------------------------------


def test_files_with_the_same_name_coexist_and_original_is_untouched(settings, tmp_path):
    first = tmp_path / "a" / "toma.wav"
    second = tmp_path / "b" / "toma.wav"
    for path, content in ((first, b"uno"), (second, b"dos")):
        path.parent.mkdir()
        path.write_bytes(content)
    before = (first.stat().st_mtime_ns, first.read_bytes())

    stored_one = store_copy(settings, first, "datasets", "d1", "originals")
    stored_two = store_copy(settings, second, "datasets", "d1", "originals")

    assert stored_one.path != stored_two.path
    assert stored_one.path.read_bytes() == b"uno"
    assert stored_two.path.read_bytes() == b"dos"
    assert stored_one.relative_path.startswith("datasets/d1/originals/")
    assert stored_one.relative_path.endswith(".wav") and "\\" not in stored_one.relative_path
    assert stored_one.sha256 == sha256_of(first) and stored_one.size_bytes == 3
    assert (first.stat().st_mtime_ns, first.read_bytes()) == before


def test_store_copy_refuses_folders_outside_storage(settings, tmp_path):
    source = tmp_path / "x.wav"
    source.write_bytes(b"x")
    with pytest.raises(UnsafePathError):
        store_copy(settings, source, "..", "fuera")


# --- limpieza ----------------------------------------------------------------


def test_cleanup_only_touches_temp(settings, tmp_path):
    permanent = {
        settings.data_dir / "datasets" / "d" / "toma.wav": b"voz",
        settings.data_dir / "models" / "m.pth": b"modelo",
        settings.data_dir / "outputs" / "salida.wav": b"res",
        settings.data_dir / "db" / "voicelab.db": b"db",
    }
    for path, content in permanent.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    (settings.data_dir / "temp" / "job1").mkdir()
    (settings.data_dir / "temp" / "job1" / "parte.wav").write_bytes(b"1234")
    (settings.data_dir / "temp" / "suelto.tmp").write_bytes(b"56")
    assert temp_size_bytes(settings) == 6

    assert cleanup_temp(settings) == 2

    assert list((settings.data_dir / "temp").iterdir()) == []
    assert (settings.data_dir / "temp").is_dir()
    for path, content in permanent.items():
        assert path.read_bytes() == content


def test_cleanup_keeps_recent_entries_when_asked(settings):
    recent = settings.data_dir / "temp" / "reciente.tmp"
    old = settings.data_dir / "temp" / "viejo.tmp"
    recent.write_bytes(b"r")
    old.write_bytes(b"v")
    an_hour_ago = time.time() - 3600
    os.utime(old, (an_hour_ago, an_hour_ago))

    assert cleanup_temp(settings, older_than_seconds=600) == 1
    assert recent.exists() and not old.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Uniones solo en Windows")
def test_cleanup_removes_a_junction_without_deleting_its_target(settings):
    target = settings.data_dir / "models"
    (target / "m.pth").write_bytes(b"modelo")
    link = settings.data_dir / "temp" / "union-a-models"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)

    assert cleanup_temp(settings) == 1

    assert not link.exists()
    assert (target / "m.pth").read_bytes() == b"modelo"


# --- ffprobe -----------------------------------------------------------------


@needs_ffmpeg
@pytest.mark.parametrize(
    ("name", "codec_args", "container"),
    [
        ("toma.wav", ["-c:a", "pcm_s16le", "-ar", "44100"], "wav"),
        ("toma.flac", ["-c:a", "flac", "-ar", "48000"], "flac"),
        ("toma.mp3", ["-c:a", "libmp3lame", "-ar", "44100"], "mp3"),
        ("toma.m4a", ["-c:a", "aac", "-ar", "48000"], "mp4"),
    ],
)
def test_probe_reads_real_audio(tmp_path, name, codec_args, container):
    path = make_audio(tmp_path / name, codec_args, seconds=1)
    probe = probe_audio(path)
    assert container in probe.container
    assert probe.channels == 1
    assert probe.sample_rate in (44100, 48000)
    assert probe.duration_seconds == pytest.approx(1.0, abs=0.1)


@needs_ffmpeg
def test_probe_rejects_mismatched_extension(tmp_path):
    mp3 = make_audio(tmp_path / "real.mp3", ["-c:a", "libmp3lame"])
    disguised = tmp_path / "falso.wav"
    disguised.write_bytes(mp3.read_bytes())
    with pytest.raises(AudioValidationError, match="no corresponde"):
        probe_audio(disguised)


@needs_ffmpeg
def test_probe_rejects_text_renamed_as_audio(tmp_path):
    fake = tmp_path / "notas.wav"
    fake.write_text("esto no es audio")
    with pytest.raises(AudioValidationError):
        probe_audio(fake)


def test_probe_rejects_empty_and_unsupported_files(tmp_path):
    empty = tmp_path / "vacio.wav"
    empty.write_bytes(b"")
    with pytest.raises(AudioValidationError, match="vacío"):
        probe_audio(empty)
    other = tmp_path / "video.mkv"
    other.write_bytes(b"x")
    with pytest.raises(AudioValidationError, match="Formato no admitido"):
        probe_audio(other)


# --- API ---------------------------------------------------------------------


def test_storage_endpoints(client, isolated_data_dir):
    (isolated_data_dir / "temp" / "x.tmp").write_bytes(b"abc")
    (isolated_data_dir / "models" / "m.pth").write_bytes(b"modelo")

    info = client.get("/v1/storage").json()
    assert info["data_dir"] == str(isolated_data_dir.resolve())
    assert info["temp_bytes"] == 3
    assert "datasets" in info["folders"]

    assert client.post("/v1/storage/temp/cleanup").json() == {"removed": 1}
    assert (isolated_data_dir / "models" / "m.pth").exists()


def test_service_start_clears_previous_session_temp(isolated_data_dir, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    (isolated_data_dir / "temp").mkdir(parents=True)
    leftover = isolated_data_dir / "temp" / "de-ayer.tmp"
    leftover.write_bytes(b"x")
    with TestClient(app):
        pass
    assert not leftover.exists()
