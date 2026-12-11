"""Paso 21: exportar resultados, perfiles de ajustes, espacio libre y estado de los componentes."""

import shutil
from collections import namedtuple

import pytest

from app import api_v1, audio_export
from app.audio_export import ExportError, export_audio, mp3_rate
from app.storage import probe_audio
from tests.test_convert import convert, ready_model, sha256, wait_conversion  # noqa: F401 - fixture
from tests.test_prepare import dataset_with_files, fake_applio, make, pytestmark  # noqa: F401 - fixtures
from tests.test_tts import fake_piper, synthesize, wait_tts  # noqa: F401 - fixture

MISSING = "00000000-0000-4000-8000-000000000000"
PARAMS = {"pitch": -5, "f0_method": "rmvpe", "index_rate": 0.75, "protect": 0.33, "volume_envelope": 1.0}


@pytest.fixture
def source(tmp_path):
    # 40 kHz, como los resultados de los modelos: MP3 no admite esa frecuencia.
    return make(tmp_path / "resultado.wav", "sine=duration=2", "-ar", "40000")


@pytest.fixture
def desktop(tmp_path):
    folder = tmp_path / "Mis audios ñ"
    folder.mkdir()
    return folder


def test_mp3_rate():
    assert [mp3_rate(r) for r in (22050, 40000, 44100, 48000, 96000, None)] == [
        22050, 44100, 44100, 48000, 48000, 48000]  # fmt: skip


@pytest.mark.parametrize(("extension", "codec", "rate"), [("mp3", "mp3", 44100), ("flac", "flac", 40000)])
def test_export_encodes(source, desktop, tmp_path, extension, codec, rate):
    before = sha256(source)
    target = export_audio(source, desktop / f"Mi canción.{extension}", tmp_path / "storage", overwrite=False)
    probe = probe_audio(target)
    assert probe.codec == codec and probe.sample_rate == rate
    assert probe.duration_seconds == pytest.approx(2, abs=0.1)
    assert sha256(source) == before
    assert [p.name for p in desktop.iterdir()] == [target.name]  # sin provisionales


def test_export_wav_is_an_exact_copy(source, desktop, tmp_path):
    target = export_audio(source, desktop / "copia.WAV", tmp_path / "storage", overwrite=False)
    assert sha256(target) == sha256(source)


def test_export_never_overwrites_without_permission(source, desktop, tmp_path):
    target = desktop / "ya existe.mp3"
    target.write_bytes(b"archivo de la usuaria")
    with pytest.raises(ExportError) as error:
        export_audio(source, target, tmp_path / "storage", overwrite=False)
    assert error.value.status == 409 and target.read_bytes() == b"archivo de la usuaria"
    export_audio(source, target, tmp_path / "storage", overwrite=True)
    assert probe_audio(target).codec == "mp3"


def test_failed_export_keeps_the_previous_file(source, desktop, tmp_path, monkeypatch):
    target = desktop / "ya existe.mp3"
    target.write_bytes(b"archivo de la usuaria")
    broken = tmp_path / "roto.wav"
    broken.write_bytes(source.read_bytes()[:20])
    monkeypatch.setattr(audio_export, "probe_audio", lambda path: probe_audio(source))
    with pytest.raises(ExportError):
        export_audio(broken, target, tmp_path / "storage", overwrite=True)
    assert target.read_bytes() == b"archivo de la usuaria"
    assert [p.name for p in desktop.iterdir()] == [target.name]


def test_export_rejects_bad_targets(source, desktop, isolated_data_dir):
    (isolated_data_dir / "models").mkdir(parents=True)
    cases = [
        ("relativa.mp3", 422),
        (desktop / "programa.exe", 422),
        (desktop / "sin extension", 422),
        (desktop / "no existe" / "a.mp3", 404),
        (isolated_data_dir / "models" / "a.wav", 409),
        (desktop / ".." / "storage" / "models" / "a.wav", 409),
    ]
    for target, status in cases:
        with pytest.raises(ExportError) as error:
            export_audio(source, type(desktop)(target), isolated_data_dir, overwrite=True)
        assert error.value.status == status, target


def test_export_conversion_and_tts(client, fake_piper, ready_model, tmp_path, desktop):
    job, conversion = wait_conversion(client, convert(client, ready_model["id"], make(tmp_path / "v.wav", "sine=duration=1")))
    assert job["status"] == "succeeded"
    url = f"/v1/conversions/{conversion['id']}/export"
    response = client.post(url, json={"target_path": str(desktop / "final.mp3")})
    assert response.status_code == 200, response.json()
    assert response.json()["size_bytes"] == (desktop / "final.mp3").stat().st_size > 0
    again = client.post(url, json={"target_path": str(desktop / "final.mp3")})
    assert again.status_code == 409 and "Ya existe" in again.json()["detail"]
    assert client.post(f"/v1/conversions/{MISSING}/export", json={"target_path": "C:/a.mp3"}).status_code == 404

    job, synthesis = wait_tts(client, synthesize(client, text="Hola."))
    assert job["status"] == "succeeded"
    response = client.post(f"/v1/tts/{synthesis['id']}/export", json={"target_path": str(desktop / "texto.flac")})
    assert response.status_code == 200, response.json()
    assert probe_audio(desktop / "texto.flac").codec == "flac"
    assert client.post(f"/v1/tts/{MISSING}/export", json={"target_path": "C:/a.mp3"}).status_code == 404


def test_presets(client):
    assert client.get("/v1/presets").json() == []
    first = client.post("/v1/presets", json={"name": " Joseph canción ", "parameters": PARAMS}).json()
    assert first["name"] == "Joseph canción" and first["parameters"] == PARAMS
    client.post("/v1/presets", json={"name": "Ashley", "parameters": {**PARAMS, "pitch": 3}})
    assert [p["name"] for p in client.get("/v1/presets").json()] == ["Ashley", "Joseph canción"]

    # Mismo nombre (sin distinguir mayúsculas): se actualiza, no se duplica.
    updated = client.post("/v1/presets", json={"name": "JOSEPH CANCIÓN", "parameters": {**PARAMS, "pitch": 1}}).json()
    assert updated["id"] == first["id"] and updated["parameters"]["pitch"] == 1
    assert len(client.get("/v1/presets").json()) == 2

    assert client.post("/v1/presets", json={"name": " ", "parameters": PARAMS}).status_code == 422
    assert client.post("/v1/presets", json={"name": "x", "parameters": {**PARAMS, "pitch": 99}}).status_code == 422
    assert client.delete(f"/v1/presets/{first['id']}").status_code == 204
    assert client.delete(f"/v1/presets/{first['id']}").status_code == 404
    assert [p["name"] for p in client.get("/v1/presets").json()] == ["Ashley"]


def test_preset_limit(client, monkeypatch):
    monkeypatch.setattr(api_v1, "MAX_PRESETS", 1)
    assert client.post("/v1/presets", json={"name": "uno", "parameters": PARAMS}).status_code == 200
    assert client.post("/v1/presets", json={"name": "dos", "parameters": PARAMS}).status_code == 409
    assert client.post("/v1/presets", json={"name": "uno", "parameters": PARAMS}).status_code == 200


def test_low_space_warning(client, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: usage(10, 5, api_v1.LOW_SPACE_BYTES - 1))
    info = client.get("/v1/storage").json()
    assert info["low_space"] is True and info["free_bytes"] == api_v1.LOW_SPACE_BYTES - 1
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: usage(10, 5, api_v1.LOW_SPACE_BYTES))
    assert client.get("/v1/storage").json()["low_space"] is False


def test_system_status(client, fake_applio, fake_piper, monkeypatch):
    components = {c["id"]: c for c in client.get("/v1/system").json()["components"]}
    assert set(components) == {"ffmpeg", "applio", "piper"}
    assert all(c["ok"] for c in components.values()), components

    def missing():
        raise api_v1.ApplioNotInstalled("Applio no está instalado")

    monkeypatch.setattr(api_v1, "locate_applio", missing)
    monkeypatch.setattr(api_v1, "find_ffmpeg", lambda: None)
    components = {c["id"]: c for c in client.get("/v1/system").json()["components"]}
    assert not components["applio"]["ok"] and "Applio" in components["applio"]["detail"]
    assert not components["ffmpeg"]["ok"] and components["piper"]["ok"]
