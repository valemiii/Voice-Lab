"""Paso 15: entrenamiento con Applio (simulado y real)."""

import json

import pytest

from tests.test_extract import extract, finish
from tests.test_jobs import FINAL, wait_for
from tests.test_prepare import (  # noqa: F401 - fixtures
    _real_applio_available,
    dataset_with_files,
    fake_applio,
    pytestmark,
    prepare,
)


def extracted_experiment(client, dataset_id, **prepare_body):
    experiment, job = prepare(client, dataset_id, **prepare_body)
    assert job["status"] == "succeeded", job
    job, _ = finish(client, extract(client, experiment["id"]))
    assert job["status"] == "succeeded", job
    return experiment


def start(client, experiment_id, expected_status=202, **body):
    body.setdefault("name", "Mi voz 1")
    response = client.post(f"/v1/experiments/{experiment_id}/trainings", json=body)
    assert response.status_code == expected_status, response.json()
    return response.json()


def wait_training(client, training, timeout=120):
    job, _ = wait_for(client, training["job"]["id"], lambda j: j["status"] in FINAL, timeout=timeout)
    return job, client.get(f"/v1/trainings/{training['id']}").json()


def test_training_plan_and_full_run(client, fake_applio, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    experiment = extracted_experiment(client, dataset["id"])

    plan = client.get(f"/v1/experiments/{experiment['id']}/training-plan?total_epoch=4&save_every_epoch=2").json()
    assert plan["ready"] is True and plan["reason"] is None
    assert plan["backend"] == "CPU" and plan["segments"] == 6 and plan["features"] == 6
    assert plan["estimated_bytes"] > 0 and plan["disk_free_bytes"] > 0
    assert plan["suggested_batch_size"] in (2, 4)
    assert plan["can_resume"] is False and plan["resume_from_epoch"] is None

    training = start(client, experiment["id"], total_epoch=4, batch_size=2, save_every_epoch=2)
    assert training["configuration"]["device"] == "cpu"
    job, detail = wait_training(client, training)
    assert job["status"] == "succeeded", job
    assert job["progress"] == 100

    result = detail["result"]
    assert result["final_epoch"] == 4 and result["start_epoch"] == 1 and result["resumed"] is False
    assert result["device"] == "cpu" and result["index_file"] == "model.index"
    assert [w["epoch"] for w in result["weights"]] == [2, 4]
    run_dir = isolated_data_dir / "experiments" / experiment["id"] / "trainings" / training["id"]
    assert (run_dir / result["model_file"]).is_file() and (run_dir / "model.index").is_file()
    assert len(result["model_sha256"]) == 64
    assert json.loads((run_dir / "training.json").read_text("utf-8"))["final_step"] == result["final_step"]

    log = (isolated_data_dir / "logs" / "jobs" / f"{job['id']}.log").read_text(encoding="utf-8")
    assert "--gpu -" in log and "--cleanup" in log and "--total-epoch 4" in log and "--batch-size 2" in log

    listed = client.get(f"/v1/experiments/{experiment['id']}/trainings").json()
    assert [t["id"] for t in listed] == [training["id"]] and listed[0]["name"] == "Mi voz 1"
    # Al terminar, el checkpoint (época 4) permite seguir entrenando.
    plan = client.get(f"/v1/experiments/{experiment['id']}/training-plan").json()
    assert plan["can_resume"] is True and plan["resume_from_epoch"] == 4


def test_training_progress_cancel_and_resume(client, fake_applio, dataset_with_files, isolated_data_dir, monkeypatch):
    dataset, _, _ = dataset_with_files
    experiment = extracted_experiment(client, dataset["id"])
    monkeypatch.setenv("FAKE_APPLIO_BATCH_SLEEP", "0.3")

    training = start(client, experiment["id"], total_epoch=6, batch_size=2, save_every_epoch=2)
    # Progreso leído del log: época 3 en curso => más del 33 %.
    job, _ = wait_for(client, training["job"]["id"], lambda j: (j["progress"] or 0) > 34, timeout=60)
    assert job["current_stage"].startswith("Época ") and "de 6" in job["current_stage"]
    assert "quedan ~" in job["message"] or "Lote" in job["message"]
    assert client.post(f"/v1/jobs/{training['job']['id']}/cancel").status_code == 200
    job, detail = wait_training(client, training)
    assert job["status"] == "cancelled" and detail["result"] is None

    plan = client.get(f"/v1/experiments/{experiment['id']}/training-plan").json()
    assert plan["can_resume"] is True
    saved = plan["resume_from_epoch"]
    assert saved in (2, 4)
    # Continuar exige más épocas que las ya guardadas.
    start(client, experiment["id"], expected_status=422, total_epoch=saved, resume=True)

    monkeypatch.setenv("FAKE_APPLIO_BATCH_SLEEP", "0")
    resumed = start(client, experiment["id"], total_epoch=6, save_every_epoch=2, resume=True)
    job, detail = wait_training(client, resumed)
    assert job["status"] == "succeeded", job
    assert detail["result"]["resumed"] is True and detail["result"]["start_epoch"] == saved + 1
    assert detail["result"]["final_epoch"] == 6
    log = (isolated_data_dir / "logs" / "jobs" / f"{job['id']}.log").read_text(encoding="utf-8")
    assert "--cleanup" not in log


def test_training_requires_extraction_and_valid_params(client, fake_applio, dataset_with_files):
    dataset, _, _ = dataset_with_files
    experiment, job = prepare(client, dataset["id"])
    assert job["status"] == "succeeded"

    plan = client.get(f"/v1/experiments/{experiment['id']}/training-plan").json()
    assert plan["ready"] is False and "extraer" in plan["reason"]
    start(client, experiment["id"], expected_status=409)

    finish(client, extract(client, experiment["id"]))
    start(client, experiment["id"], expected_status=422, batch_size=0)
    start(client, experiment["id"], expected_status=422, total_epoch=5000)
    start(client, experiment["id"], expected_status=422, name="   ")
    start(client, experiment["id"], expected_status=409, resume=True)  # nada guardado aún
    missing = "00000000-0000-4000-8000-000000000000"
    assert client.post(f"/v1/experiments/{missing}/trainings", json={"name": "x"}).status_code == 404
    assert client.get(f"/v1/trainings/{missing}").status_code == 404


def test_training_rejects_second_run_while_busy(client, fake_applio, dataset_with_files, monkeypatch):
    dataset, _, _ = dataset_with_files
    experiment = extracted_experiment(client, dataset["id"])
    monkeypatch.setenv("FAKE_APPLIO_BATCH_SLEEP", "0.2")
    training = start(client, experiment["id"], total_epoch=10)
    busy = client.post(f"/v1/experiments/{experiment['id']}/trainings", json={"name": "Otra"})
    assert busy.status_code == 409
    client.post(f"/v1/jobs/{training['job']['id']}/cancel")
    wait_training(client, training)


def test_training_fails_when_applio_fails(client, fake_applio, dataset_with_files, monkeypatch):
    dataset, _, _ = dataset_with_files
    experiment = extracted_experiment(client, dataset["id"])
    monkeypatch.setenv("FAKE_APPLIO_TRAIN_FAIL", "1")
    job, detail = wait_training(client, start(client, experiment["id"], total_epoch=2))
    assert job["status"] == "failed" and job["error_code"] == "train_failed"
    assert detail["result"] is None


@pytest.mark.skipif(not _real_applio_available(), reason="Applio no instalado (scripts/setup_applio.ps1)")
def test_train_with_real_applio(client, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    experiment = extracted_experiment(client, dataset["id"], sample_rate=40000)
    training = start(client, experiment["id"], total_epoch=2, batch_size=2, save_every_epoch=1)
    job, detail = wait_training(client, training, timeout=900)
    assert job["status"] == "succeeded", job
    result = detail["result"]
    assert result["final_epoch"] == 2 and result["device"] == "cpu"
    assert [w["epoch"] for w in result["weights"]] == [1, 2]
    model_dir = isolated_data_dir / "experiments" / experiment["id"] / "applio" / "model"
    assert any(model_dir.glob("G_*.pth")) and any(model_dir.glob("D_*.pth"))
    # Tamaños reales para la estimación de espacio (se imprimen con pytest -s).
    sizes = {p.name: p.stat().st_size for p in model_dir.rglob("*") if p.is_file()}
    print("TAMAÑOS", json.dumps({k: v for k, v in sizes.items() if v > 1_000_000}), result["weights"])
    print("TOTAL_MODEL_DIR", sum(sizes.values()))
