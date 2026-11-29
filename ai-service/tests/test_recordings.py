import shutil
import subprocess

import pytest

from app.audio_analysis import analyze_audio

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FFMPEG or not shutil.which("ffprobe"), reason="FFmpeg no instalado")


def make(path, source, *args):
    """Genera audio de prueba con FFmpeg; `source` es un grafo lavfi."""
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", source, *args, str(path)], check=True)
    return path


CLEAN = "sine=frequency=220:duration=3"


@pytest.fixture
def clean_wav(tmp_path):
    return make(tmp_path / "limpia.wav", CLEAN, "-ar", "44100")


# --- análisis ----------------------------------------------------------------


def test_clean_recording_has_no_warnings(clean_wav):
    analysis = analyze_audio(clean_wav)
    assert analysis.warnings == []
    assert analysis.clipped_samples == 0
    assert -30 < analysis.mean_volume_db < -10
    assert analysis.probe.duration_seconds == pytest.approx(3, abs=0.1)


@pytest.mark.parametrize(
    ("name", "source", "args", "expected"),
    [
        ("saturada.wav", CLEAN, ["-af", "volume=20"], "saturación"),
        ("baja.wav", CLEAN, ["-af", "volume=0.02"], "Volumen muy bajo"),
        ("silencios.wav", "sine=frequency=220:duration=1", ["-af", "apad=pad_dur=4"], "Silencio excesivo"),
        ("silencio.wav", "anullsrc=r=44100:cl=mono", ["-t", "2"], "No se detectó sonido"),
        ("8k.wav", CLEAN, ["-ar", "8000"], "Frecuencia de muestreo baja"),
        ("corta.wav", "sine=frequency=220:duration=0.4", [], "muy corta"),
    ],
)
def test_problems_produce_warnings(tmp_path, name, source, args, expected):
    analysis = analyze_audio(make(tmp_path / name, source, *args))
    assert any(expected in warning for warning in analysis.warnings), analysis.warnings


def test_analysis_does_not_modify_the_file(clean_wav):
    before = clean_wav.read_bytes(), clean_wav.stat().st_mtime_ns
    analyze_audio(clean_wav)
    assert (clean_wav.read_bytes(), clean_wav.stat().st_mtime_ns) == before


# --- API ---------------------------------------------------------------------


@pytest.fixture
def dataset(client):
    project = client.post("/v1/projects", json={"name": "Mi voz"}).json()
    return client.post("/v1/datasets", json={"project_id": project["id"], "name": "Sesión 1"}).json()


def test_analyze_endpoint(client, clean_wav):
    response = client.post("/v1/audio/analyze", json={"path": str(clean_wav)})
    assert response.status_code == 200
    body = response.json()
    assert body["sample_rate"] == 44100 and body["channels"] == 1 and body["warnings"] == []
    assert client.post("/v1/audio/analyze", json={"path": "relativa.wav"}).status_code == 422


def test_import_three_formats_and_summary(client, dataset, tmp_path, isolated_data_dir):
    sources = [
        make(tmp_path / "uno.wav", CLEAN),
        make(tmp_path / "dos.mp3", "sine=frequency=330:duration=2", "-c:a", "libmp3lame"),
        make(tmp_path / "tres.flac", "sine=frequency=440:duration=1", "-af", "volume=20"),
    ]
    url = f"/v1/datasets/{dataset['id']}/files"
    imported = [client.post(url, json={"path": str(path)}) for path in sources]
    assert [r.status_code for r in imported] == [201, 201, 201]
    flac = imported[2].json()
    assert flac["validation_status"] == "warning"
    assert any("saturación" in w for w in flac["warnings"])
    assert imported[0].json()["validation_status"] == "accepted"

    listed = client.get(url).json()
    assert [f["original_name"] for f in listed] == ["uno.wav", "dos.mp3", "tres.flac"]
    assert [f["format"] for f in listed] == ["wav", "mp3", "flac"]
    total = client.get(f"/v1/datasets/{dataset['id']}").json()["total_duration_seconds"]
    assert total == pytest.approx(6, abs=0.2)

    originals = list((isolated_data_dir / "datasets" / dataset["id"] / "originals").iterdir())
    assert len(originals) == 3
    for source in sources:
        assert source.exists(), "el original de la usuaria sigue en su sitio"


def test_same_name_coexists_but_identical_audio_is_rejected(client, dataset, tmp_path):
    url = f"/v1/datasets/{dataset['id']}/files"
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = make(tmp_path / "a" / "toma.wav", CLEAN)
    other = make(tmp_path / "b" / "toma.wav", "sine=frequency=500:duration=2")
    assert client.post(url, json={"path": str(first)}).status_code == 201
    assert client.post(url, json={"path": str(other)}).status_code == 201

    copy = tmp_path / "copia.wav"
    copy.write_bytes(first.read_bytes())
    duplicate = client.post(url, json={"path": str(copy)})
    assert duplicate.status_code == 409
    assert "toma.wav" in duplicate.json()["detail"]
    assert len(client.get(url).json()) == 2


def test_invalid_file_is_rejected_and_not_copied(client, dataset, tmp_path, isolated_data_dir):
    fake = tmp_path / "notas.wav"
    fake.write_text("no es audio")
    response = client.post(f"/v1/datasets/{dataset['id']}/files", json={"path": str(fake)})
    assert response.status_code == 422
    assert "audio" in response.json()["detail"]
    originals = isolated_data_dir / "datasets" / dataset["id"] / "originals"
    assert not originals.exists() or list(originals.iterdir()) == []
    missing = client.post(f"/v1/datasets/{dataset['id']}/files", json={"path": str(tmp_path / "no.wav")})
    assert missing.status_code == 404


def test_remove_file_deletes_only_the_internal_copy(client, dataset, clean_wav):
    url = f"/v1/datasets/{dataset['id']}/files"
    record = client.post(url, json={"path": str(clean_wav)}).json()
    location = client.get(f"{url}/{record['id']}/location").json()["path"]

    assert client.delete(f"/v1/datasets/{dataset['id']}").status_code == 409
    assert client.delete(f"{url}/{record['id']}").status_code == 204

    assert client.get(url).json() == []
    assert not __import__("pathlib").Path(location).exists()
    assert clean_wav.exists()
    assert client.get(f"/v1/datasets/{dataset['id']}").json()["total_duration_seconds"] == 0
    assert client.delete(f"/v1/datasets/{dataset['id']}").status_code == 204


def test_file_routes_check_the_dataset(client, dataset, clean_wav):
    other = client.post("/v1/datasets", json={"project_id": dataset["project_id"], "name": "Otro"}).json()
    record = client.post(f"/v1/datasets/{dataset['id']}/files", json={"path": str(clean_wav)}).json()
    assert client.delete(f"/v1/datasets/{other['id']}/files/{record['id']}").status_code == 404
    assert client.get(f"/v1/datasets/{other['id']}/files/{record['id']}/location").status_code == 404
