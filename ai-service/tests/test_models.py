"""Paso 16: exportar el modelo a «Mis modelos», comprobarlo y borrarlo (Applio simulado y real)."""

import hashlib
import json

import pytest

from app.jobs.export import parse_model_information
from tests.test_jobs import FINAL, wait_for
from tests.test_prepare import (  # noqa: F401 - fixtures
    _real_applio_available,
    dataset_with_files,
    fake_applio,
    pytestmark,
)
from tests.test_train import extracted_experiment, start, wait_training

# Salida literal de `core.py model-information` con Applio 3.7.2 sobre el modelo de la usuaria
# (2026-12-02); falta el salto de línea antes de "Hash".
REAL_OUTPUT = """Loaded model from C:/x/model_2e_44s.pth
Model Name: model
Model Creator: None
Epochs: 2
Steps: 44
Vocoder: HiFi-GAN
Sampling Rate: 40000
Dataset Length: 00:03:01
Creation Date: 2026-12-02 11:20:26
Embedder Model: contentvec
Max Speakers ID: 1Hash: e716293a0cfcd1bb21a9663765576f6f634bc52b9efec285a22a4c8b1da4b77e
"""


def test_parse_model_information_real_output():
    info = parse_model_information(REAL_OUTPUT)
    assert info == {
        "model_name": "model",
        "author": None,
        "vocoder": "HiFi-GAN",
        "dataset_length": "00:03:01",
        "creation_date": "2026-12-02 11:20:26",
        "embedder": "contentvec",
        "epochs": 2,
        "steps": 44,
        "sample_rate": 40000,
        "speakers": 1,
        "applio_hash": "e716293a0cfcd1bb21a9663765576f6f634bc52b9efec285a22a4c8b1da4b77e",
    }
    assert parse_model_information("Traceback ...")["epochs"] is None


def trained(client, dataset_id, **train_body):
    experiment = extracted_experiment(client, dataset_id)
    job, detail = wait_training(client, start(client, experiment["id"], **train_body))
    assert job["status"] == "succeeded", job
    return experiment, detail


def export(client, training_id, expected_status=202, name="Mi voz"):
    response = client.post(f"/v1/trainings/{training_id}/export", json={"name": name})
    assert response.status_code == expected_status, response.json()
    return response.json()


def wait_model(client, model, timeout=120):
    wait_for(client, model["job"]["id"], lambda j: j["status"] in FINAL, timeout=timeout)
    return client.get(f"/v1/models/{model['id']}").json()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_export_verify_and_delete(client, fake_applio, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    experiment, training = trained(client, dataset["id"], total_epoch=4, save_every_epoch=2)
    run_dir = isolated_data_dir / "experiments" / experiment["id"] / "trainings" / training["id"]

    model = wait_model(client, export(client, training["id"], name="  Mi voz  "))
    assert model["status"] == "ready" and model["problem"] is None, model
    assert model["name"] == "Mi voz" and model["training_run_id"] == training["id"]
    assert model["engine"] == "applio" and model["sample_rate"] == 40000 and model["embedder"] == "contentvec"

    folder = isolated_data_dir / "models" / model["id"]
    assert sorted(p.name for p in folder.iterdir()) == ["README.txt", "model.index", "model.json", "model.pth"]
    # Es el peso de inferencia final de Applio (época 4), no un checkpoint G_/D_.
    assert (folder / "model.pth").read_bytes() == (run_dir / training["result"]["model_file"]).read_bytes()
    assert (folder / "model.index").read_bytes() == (run_dir / "model.index").read_bytes()
    metadata = json.loads((folder / "model.json").read_text("utf-8"))
    assert metadata == model["metadata"]
    assert metadata["applio"]["epochs"] == 4 and metadata["applio"]["vocoder"] == "HiFi-GAN"
    assert metadata["files"]["model.pth"]["sha256"] == sha256(folder / "model.pth")
    assert metadata["files"]["model.index"]["sha256"] == sha256(folder / "model.index")
    assert metadata["training"]["device"] == "cpu" and metadata["training"]["run_id"] == training["id"]
    assert "Mi voz" in (folder / "README.txt").read_text("utf-8")
    # El entrenamiento sigue intacto y sabe que ya está exportado.
    assert (run_dir / training["result"]["model_file"]).is_file()
    assert client.get(f"/v1/trainings/{training['id']}").json()["exported_model_id"] == model["id"]
    export(client, training["id"], expected_status=409)
    assert [m["id"] for m in client.get("/v1/models").json()] == [model["id"]]

    # Comprobar: correcto; luego con el archivo alterado => invalid con el motivo.
    checked = wait_model(client, client.post(f"/v1/models/{model['id']}/verify").json())
    assert checked["status"] == "ready" and checked["job"]["type"] == "verify_model"
    (folder / "model.index").write_bytes(b"alterado")
    checked = wait_model(client, client.post(f"/v1/models/{model['id']}/verify").json())
    assert checked["status"] == "invalid" and "model.index" in checked["problem"]

    # Borrar quita la carpeta y el registro; el entrenamiento se puede volver a exportar.
    assert client.delete(f"/v1/models/{model['id']}").status_code == 204
    assert not folder.exists() and client.get(f"/v1/models/{model['id']}").status_code == 404
    assert (run_dir / training["result"]["model_file"]).is_file()
    assert client.get(f"/v1/trainings/{training['id']}").json()["exported_model_id"] is None
    assert wait_model(client, export(client, training["id"]))["status"] == "ready"


def test_export_builds_missing_index_with_core_index(client, fake_applio, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    experiment, training = trained(client, dataset["id"], total_epoch=2, save_every_epoch=1)
    experiment_dir = isolated_data_dir / "experiments" / experiment["id"]
    (experiment_dir / "trainings" / training["id"] / "model.index").unlink()
    (experiment_dir / "applio" / "model" / "model.index").unlink()

    model = wait_model(client, export(client, training["id"]))
    assert model["status"] == "ready", model
    assert (isolated_data_dir / "models" / model["id"] / "model.index").read_bytes() == b"indice nuevo"
    log = (isolated_data_dir / "logs" / "jobs" / f"{model['job']['id']}.log").read_text("utf-8")
    assert "core.py index --model-name model --index-algorithm Auto" in log


def test_export_failures_leave_nothing_half_done(client, fake_applio, dataset_with_files, isolated_data_dir, monkeypatch):
    dataset, _, _ = dataset_with_files
    experiment, training = trained(client, dataset["id"], total_epoch=2, save_every_epoch=1)
    run_dir = isolated_data_dir / "experiments" / experiment["id"] / "trainings" / training["id"]
    weights = run_dir / training["result"]["model_file"]
    original = weights.read_bytes()

    # Modelo alterado después de entrenar: no se exporta.
    weights.write_bytes(b"otra cosa")
    model = wait_model(client, export(client, training["id"]))
    assert model["status"] == "invalid" and "cambió" in model["problem"]
    assert model["job"]["error_code"] == "model_changed"
    assert not (isolated_data_dir / "models" / model["id"]).exists()
    assert client.delete(f"/v1/models/{model['id']}").status_code == 204

    # Applio no puede leer el archivo (mismo SHA-256 que training.json, pero no es un modelo).
    weights.write_bytes(b"basura que no es un modelo")
    record = json.loads((run_dir / "training.json").read_text("utf-8"))
    record["model_sha256"] = sha256(weights)
    (run_dir / "training.json").write_text(json.dumps(record), encoding="utf-8")
    model = wait_model(client, export(client, training["id"]))
    assert model["status"] == "invalid" and model["job"]["error_code"] == "invalid_model"
    assert not (isolated_data_dir / "models" / model["id"]).exists()
    assert client.delete(f"/v1/models/{model['id']}").status_code == 204

    # Falta el índice y Applio no consigue crearlo.
    weights.write_bytes(original)
    record["model_sha256"] = sha256(weights)
    (run_dir / "training.json").write_text(json.dumps(record), encoding="utf-8")
    (run_dir / "model.index").unlink()
    (isolated_data_dir / "experiments" / experiment["id"] / "applio" / "model" / "model.index").unlink()
    monkeypatch.setenv("FAKE_APPLIO_INDEX_FAIL", "1")
    model = wait_model(client, export(client, training["id"]))
    assert model["status"] == "invalid" and model["job"]["error_code"] == "index_failed"


def test_export_validation(client, fake_applio, dataset_with_files, isolated_data_dir, monkeypatch):
    dataset, _, _ = dataset_with_files
    experiment = extracted_experiment(client, dataset["id"])
    monkeypatch.setenv("FAKE_APPLIO_TRAIN_FAIL", "1")
    job, failed = wait_training(client, start(client, experiment["id"], total_epoch=2))
    assert job["status"] == "failed"
    export(client, failed["id"], expected_status=409)
    export(client, failed["id"], expected_status=422, name="   ")
    missing = "00000000-0000-4000-8000-000000000000"
    assert client.post(f"/v1/trainings/{missing}/export", json={"name": "x"}).status_code == 404
    assert client.post(f"/v1/models/{missing}/verify").status_code == 404
    assert client.delete(f"/v1/models/{missing}").status_code == 404
    assert client.get("/v1/models").json() == []


def test_model_with_deleted_files_is_invalid(client, fake_applio, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    _, training = trained(client, dataset["id"], total_epoch=2, save_every_epoch=1)
    model = wait_model(client, export(client, training["id"]))
    (isolated_data_dir / "models" / model["id"] / "model.pth").unlink()
    listed = client.get("/v1/models").json()[0]
    assert listed["status"] == "invalid" and "Faltan archivos" in listed["problem"]


@pytest.mark.skipif(not _real_applio_available(), reason="Applio no instalado (scripts/setup_applio.ps1)")
def test_export_with_real_applio(client, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    experiment = extracted_experiment(client, dataset["id"], sample_rate=40000)
    job, training = wait_training(
        client, start(client, experiment["id"], total_epoch=1, batch_size=2, save_every_epoch=1), timeout=900
    )
    assert job["status"] == "succeeded", job
    model = wait_model(client, export(client, training["id"]), timeout=300)
    assert model["status"] == "ready", model
    info = model["metadata"]["applio"]
    assert info["epochs"] == 1 and info["sample_rate"] == 40000 and info["vocoder"] == "HiFi-GAN"
    assert info["embedder"] == "contentvec" and len(info["applio_hash"]) == 64
    checked = wait_model(client, client.post(f"/v1/models/{model['id']}/verify").json(), timeout=300)
    assert checked["status"] == "ready", checked
