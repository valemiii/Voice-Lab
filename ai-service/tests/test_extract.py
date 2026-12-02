"""Paso 14: extracción de características con Applio (simulado y real)."""

import json

import pytest

from tests.test_jobs import FINAL, wait_for
from tests.test_prepare import (  # noqa: F401 - fixtures
    _real_applio_available,
    dataset_with_files,
    fake_applio,
    pytestmark,
    prepare,
)


def extract(client, experiment_id, expected_status=202, **body):
    response = client.post(f"/v1/experiments/{experiment_id}/extract", json=body)
    assert response.status_code == expected_status, response.json()
    return response.json()


def finish(client, experiment):
    job, _ = wait_for(client, experiment["extract_job"]["id"], lambda j: j["status"] in FINAL, timeout=300)
    return job, client.get(f"/v1/experiments/{experiment['id']}").json()


def test_extract_records_params_and_is_not_repeated(client, fake_applio, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    experiment, _ = prepare(client, dataset["id"])

    started = extract(client, experiment["id"])
    job, detail = finish(client, started)
    assert job["status"] == "succeeded", job
    assert detail["extraction"]["f0_method"] == "rmvpe"
    assert detail["extraction"]["embedder_model"] == "contentvec"
    assert detail["extraction"]["device"] == "cpu"
    assert detail["extraction"]["features"] == detail["extraction"]["segments"] == 6
    record = json.loads((isolated_data_dir / "experiments" / experiment["id"] / "extraction.json").read_text("utf-8"))
    assert record["params"]["include_mutes"] == 2 and len(record["fingerprint"]) == 64
    log = (isolated_data_dir / "logs" / "jobs" / f"{job['id']}.log").read_text(encoding="utf-8")
    assert "--f0-method rmvpe" in log and "--embedder-model contentvec" in log

    # Mismos segmentos y parámetros: no se lanza otro trabajo.
    again = extract(client, experiment["id"], expected_status=200)
    assert again["extract_job"]["id"] == job["id"]

    # Otro método de tono: se vuelve a extraer.
    other = extract(client, experiment["id"], f0_method="fcpe")
    assert other["extract_job"]["id"] != job["id"]
    _, detail = finish(client, other)
    assert detail["extraction"]["f0_method"] == "fcpe"


def test_extract_detects_changed_segments(client, fake_applio, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    experiment, _ = prepare(client, dataset["id"])
    sliced = isolated_data_dir / "experiments" / experiment["id"] / "applio" / "model" / "sliced_audios"
    next(sliced.iterdir()).write_bytes(b"cambiado")
    job, _ = finish(client, extract(client, experiment["id"]))
    assert job["status"] == "failed" and job["error_code"] == "segments_changed"


def test_extract_fails_when_applio_produces_nothing(client, fake_applio, dataset_with_files, monkeypatch):
    dataset, _, _ = dataset_with_files
    experiment, _ = prepare(client, dataset["id"])
    monkeypatch.setenv("FAKE_APPLIO_EXTRACT_FAIL", "1")
    job, detail = finish(client, extract(client, experiment["id"]))
    assert job["status"] == "failed" and job["error_code"] == "extract_failed"
    assert detail["extraction"] is None


def test_extract_requires_finished_preparation(client, fake_applio, dataset_with_files, monkeypatch):
    dataset, _, _ = dataset_with_files
    monkeypatch.setenv("FAKE_APPLIO_EMPTY", "1")
    experiment, _ = prepare(client, dataset["id"])
    response = client.post(f"/v1/experiments/{experiment['id']}/extract", json={})
    assert response.status_code == 409
    assert client.post(f"/v1/experiments/{experiment['id']}/extract", json={"f0_method": "harvest"}).status_code == 422
    missing = "00000000-0000-4000-8000-000000000000"
    assert client.post(f"/v1/experiments/{missing}/extract", json={}).status_code == 404


@pytest.mark.skipif(not _real_applio_available(), reason="Applio no instalado (scripts/setup_applio.ps1)")
def test_extract_with_real_applio(client, dataset_with_files, isolated_data_dir):
    dataset, _, _ = dataset_with_files
    experiment, job = prepare(client, dataset["id"], sample_rate=40000)
    assert job["status"] == "succeeded"
    job, detail = finish(client, extract(client, experiment["id"]))
    assert job["status"] == "succeeded", job
    assert detail["extraction"]["features"] > 0
    assert detail["extraction"]["features"] == detail["extraction"]["segments"]
    model_dir = isolated_data_dir / "experiments" / experiment["id"] / "applio" / "model"
    assert (model_dir / "filelist.txt").is_file() and (model_dir / "config.json").is_file()
