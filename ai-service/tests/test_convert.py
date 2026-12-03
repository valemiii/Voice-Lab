"""Paso 10: convertir un audio con un modelo de «Mis modelos» (Applio simulado y real)."""

import hashlib
import json

import pytest

from app.engines.applio import ApplioRuntime
from app.engines.conversion import ConversionParams
from app.engines.conversion.applio_adapter import ApplioConversionEngine, torch_device
from app.jobs.convert import output_name
from tests.test_jobs import FINAL, wait_for
from tests.test_models import export, trained, wait_model
from tests.test_prepare import (  # noqa: F401 - fixtures
    _real_applio_available,
    dataset_with_files,
    fake_applio,
    make,
    pytestmark,
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def ready_model(client, fake_applio, dataset_with_files):
    dataset, _, _ = dataset_with_files
    _, training = trained(client, dataset["id"], total_epoch=2, save_every_epoch=1)
    model = wait_model(client, export(client, training["id"], name="Mi voz"))
    assert model["status"] == "ready", model
    return model


def convert(client, model_id, source, expected_status=202, **params):
    response = client.post("/v1/conversions", json={"model_id": model_id, "source_path": str(source), **params})
    assert response.status_code == expected_status, response.json()
    return response.json()


def wait_conversion(client, conversion, timeout=120):
    job, _ = wait_for(client, conversion["job"]["id"], lambda j: j["status"] in FINAL, timeout=timeout)
    return job, client.get(f"/v1/conversions/{conversion['id']}").json()


def test_convert_external_audio(client, ready_model, tmp_path, isolated_data_dir):
    source = make(tmp_path / "Mi canción (demo).mp3", "sine=frequency=262:duration=2", "-c:a", "libmp3lame")
    before = (sha256(source), source.stat().st_mtime_ns)

    created = convert(client, ready_model["id"], source, pitch=-3, f0_method="fcpe", index_rate=0.5, protect=0.4)
    assert created["model_name"] == "Mi voz" and created["original_name"] == "Mi canción (demo).mp3"
    job, conversion = wait_conversion(client, created)
    assert job["status"] == "succeeded", job

    # El original de la usuaria no cambia; se trabajó sobre una copia en inputs/<id>/.
    assert (sha256(source), source.stat().st_mtime_ns) == before
    copies = list((isolated_data_dir / "inputs" / conversion["id"]).iterdir())
    assert len(copies) == 1 and sha256(copies[0]) == before[0]

    folder = isolated_data_dir / "outputs" / conversion["id"]
    assert sorted(p.name for p in folder.iterdir()) == ["Mi canción demo - Mi voz.wav", "conversion.json"]
    assert conversion["output_path"] == f"outputs/{conversion['id']}/Mi canción demo - Mi voz.wav"
    assert conversion["duration_seconds"] == pytest.approx(2.0, abs=0.1)
    # El Python de las pruebas no tiene torch: el dispositivo no se inventa.
    assert conversion["device"] in ("cpu", "unknown")
    result = json.loads((folder / "conversion.json").read_text("utf-8"))
    assert result == conversion["result"]
    assert result["parameters"] == {
        "pitch": -3,
        "f0_method": "fcpe",
        "index_rate": 0.5,
        "protect": 0.4,
        "volume_envelope": 1.0,
        "embedder": "contentvec",
    }
    assert result["model"]["id"] == ready_model["id"]
    assert result["model"]["model_sha256"] == ready_model["metadata"]["files"]["model.pth"]["sha256"]
    assert result["input"]["sha256"] == before[0] and result["engine_seconds"] == 0.42
    assert result["output"]["sha256"] == sha256(folder / result["output"]["file"])

    # Argumentos que recibió Applio: solo los del --help.
    log = (isolated_data_dir / "logs" / "jobs" / f"{job['id']}.log").read_text("utf-8")
    for expected in ("--pitch -3", "--f0-method fcpe", "--index-rate 0.5", "--protect 0.4",
                     "--volume-envelope 1", "--export-format WAV", "--embedder-model contentvec"):  # fmt: skip
        assert expected in log
    assert [c["id"] for c in client.get("/v1/conversions").json()] == [conversion["id"]]

    # Ubicaciones para escuchar y abrir la carpeta.
    base = f"/v1/conversions/{conversion['id']}/files"
    assert client.get(f"{base}/input").json()["path"] == str(copies[0])
    assert client.get(f"{base}/output").json()["path"] == str(folder / "Mi canción demo - Mi voz.wav")
    assert client.get(f"{base}/otro").status_code == 422


def test_deleting_the_model_keeps_the_history(client, ready_model, tmp_path):
    source = make(tmp_path / "voz.wav", "sine=duration=1")
    job, conversion = wait_conversion(client, convert(client, ready_model["id"], source))
    assert job["status"] == "succeeded"
    assert client.delete(f"/v1/models/{ready_model['id']}").status_code == 204
    kept = client.get(f"/v1/conversions/{conversion['id']}").json()
    assert kept["model_id"] is None and kept["model_name"] == "Mi voz" and kept["output_path"]


def test_conversion_failures_leave_no_output(client, ready_model, tmp_path, isolated_data_dir, monkeypatch):
    source = make(tmp_path / "voz.flac", "sine=duration=1")

    monkeypatch.setenv("FAKE_APPLIO_INFER_FAIL", "1")
    job, conversion = wait_conversion(client, convert(client, ready_model["id"], source))
    assert job["status"] == "failed" and job["error_code"] == "convert_failed"
    assert conversion["output_path"] is None and conversion["result"] is None
    assert client.get(f"/v1/conversions/{conversion['id']}/files/output").status_code == 404
    assert not (isolated_data_dir / "outputs" / conversion["id"]).exists()
    monkeypatch.delenv("FAKE_APPLIO_INFER_FAIL")

    # Applio sale con 0 pero no escribe nada: también es un fallo.
    monkeypatch.setenv("FAKE_APPLIO_INFER_SILENT", "1")
    job, conversion = wait_conversion(client, convert(client, ready_model["id"], source))
    assert job["status"] == "failed" and job["error_code"] == "convert_failed"
    assert not (isolated_data_dir / "outputs" / conversion["id"]).exists()
    monkeypatch.delenv("FAKE_APPLIO_INFER_SILENT")

    # El índice cambió después de exportar.
    (isolated_data_dir / "models" / ready_model["id"] / "model.index").write_bytes(b"alterado")
    job, conversion = wait_conversion(client, convert(client, ready_model["id"], source))
    assert job["status"] == "failed" and job["error_code"] == "invalid_model"
    assert "model.index" in job["error_message"]
    assert not (isolated_data_dir / "outputs" / conversion["id"]).exists()
    assert source.is_file()


def test_conversion_can_be_cancelled(client, ready_model, tmp_path, isolated_data_dir, monkeypatch):
    source = make(tmp_path / "voz.wav", "sine=duration=1")
    monkeypatch.setenv("FAKE_APPLIO_SLEEP", "30")
    created = convert(client, ready_model["id"], source)
    wait_for(client, created["job"]["id"], lambda j: j["current_stage"] == "Convirtiendo", timeout=60)
    assert client.post(f"/v1/jobs/{created['job']['id']}/cancel").status_code == 200
    job, _ = wait_conversion(client, created, timeout=30)
    assert job["status"] == "cancelled"
    assert not (isolated_data_dir / "outputs" / created["id"]).exists()


def test_conversion_validation(client, ready_model, tmp_path, isolated_data_dir):
    good = make(tmp_path / "voz.wav", "sine=duration=1")
    fake = tmp_path / "texto.wav"
    fake.write_text("esto no es audio")
    missing_model = "00000000-0000-4000-8000-000000000000"
    convert(client, missing_model, good, expected_status=404)
    convert(client, ready_model["id"], "relativa/voz.wav", expected_status=422)
    convert(client, ready_model["id"], tmp_path / "no-existe.wav", expected_status=404)
    convert(client, ready_model["id"], fake, expected_status=422)
    for params in ({"pitch": 25}, {"pitch": 1.5}, {"index_rate": 1.1}, {"protect": 0.6},
                   {"volume_envelope": -0.1}, {"f0_method": "hybrid[crepe+rmvpe]"}, {"extra": 1}):  # fmt: skip
        convert(client, ready_model["id"], good, expected_status=422, **params)
    assert client.get("/v1/conversions").json() == []
    assert not (isolated_data_dir / "inputs").exists() or not any((isolated_data_dir / "inputs").iterdir())
    assert client.get(f"/v1/conversions/{missing_model}").status_code == 404


def test_model_not_ready_cannot_convert(client, ready_model, tmp_path, isolated_data_dir):
    (isolated_data_dir / "models" / ready_model["id"] / "model.pth").unlink()
    detail = convert(client, ready_model["id"], make(tmp_path / "voz.wav", "sine=duration=1"), expected_status=409)
    assert "Faltan archivos" in detail["detail"]


def test_capabilities_and_device_detection(client, fake_applio, tmp_path):
    capabilities = client.get("/v1/conversion/capabilities").json()
    assert capabilities["parameters"]["pitch"] == {"min": -24, "max": 24, "default": 0}
    assert capabilities["parameters"]["f0_method"]["choices"] == ["rmvpe", "fcpe", "crepe"]
    assert capabilities["output_format"] == "WAV"

    venv = tmp_path / "venv"
    (venv / "Scripts").mkdir(parents=True)
    runtime = ApplioRuntime(python=venv / "Scripts" / "python.exe", runtime_dir=tmp_path)
    assert torch_device(runtime)[0] == "unknown"
    version = venv / "Lib" / "site-packages" / "torch" / "version.py"
    version.parent.mkdir(parents=True)
    version.write_text("__version__ = '2.11.0+cpu'\ncuda: Optional[str] = None\nhip: Optional[str] = None\n")
    assert torch_device(runtime) == ("cpu", "PyTorch 2.11.0+cpu sin soporte de GPU: Applio usa la CPU")
    version.write_text("__version__ = '2.11.0+cu128'\ncuda: Optional[str] = '12.8'\nhip: Optional[str] = None\n")
    assert torch_device(runtime)[0] == "unknown"


def test_adapter_rejects_values_outside_the_help(tmp_path):
    engine = ApplioConversionEngine(ApplioRuntime(python=tmp_path / "python.exe", runtime_dir=tmp_path))
    paths = (tmp_path / "in.wav", tmp_path / "out.wav", tmp_path / "m.pth", tmp_path / "m.index")
    for params in (ConversionParams(pitch=30), ConversionParams(protect=0.9), ConversionParams(f0_method="x")):
        with pytest.raises(ValueError):
            engine.convert_audio(*paths, params, embedder="contentvec", on_line=print, should_cancel=lambda: False)


def test_output_name_is_safe():
    assert output_name("Mi canción (demo).mp3", "Ashley v1") == "Mi canción demo - Ashley v1.wav"
    assert output_name("..\\..\\x.wav", "a/b") == "x - ab.wav"
    assert output_name("???.wav", "***") == "audio - modelo.wav"


@pytest.mark.skipif(not _real_applio_available(), reason="Applio no instalado (scripts/setup_applio.ps1)")
def test_convert_with_real_applio(client, dataset_with_files, tmp_path, isolated_data_dir):
    from tests.test_train import extracted_experiment, start, wait_training

    dataset, _, _ = dataset_with_files
    experiment = extracted_experiment(client, dataset["id"], sample_rate=40000)
    job, training = wait_training(
        client, start(client, experiment["id"], total_epoch=1, batch_size=2, save_every_epoch=1), timeout=900
    )
    assert job["status"] == "succeeded", job
    model = wait_model(client, export(client, training["id"]), timeout=300)
    assert model["status"] == "ready", model

    source = make(tmp_path / "externo.m4a", "sine=frequency=200:duration=3", "-c:a", "aac")
    before = sha256(source)
    job, conversion = wait_conversion(client, convert(client, model["id"], source), timeout=600)
    assert job["status"] == "succeeded", job
    assert conversion["device"] == "cpu"
    assert conversion["duration_seconds"] == pytest.approx(3.0, abs=0.2)
    assert conversion["result"]["output"]["sample_rate"] == 40000
    assert conversion["result"]["engine_seconds"] > 0
    assert sha256(source) == before
