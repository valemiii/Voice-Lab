"""Paso 12: hardware, backends de cálculo, elección y diagnóstico con medición real."""

import json

from app.engines.compute import Hardware, list_supported_backends, os_label, parse_gpu
from tests.test_convert import ready_model  # noqa: F401 - fixture
from tests.test_jobs import FINAL, wait_for
from tests.test_prepare import dataset_with_files, fake_applio, pytestmark  # noqa: F401 - fixtures

USER_GPU = parse_gpu(
    "AMD Radeon(TM) Graphics",
    "31.0.21024.2004",
    2147483648,
    r"PCI\VEN_1002&DEV_164C&SUBSYS_3F9417AA&REV_C2\4&1185D5E4&0&0041",
)


def hardware(*gpus):
    return Hardware(os="Windows 11", cpu="AMD Ryzen 5 5500U", logical_cpus=12, ram_bytes=16, gpus=list(gpus))


def by_id(statuses):
    return {status.id: status for status in statuses}


def test_gpu_identification():
    # La GPU de la usuaria (Ryzen 5 5500U): Vega integrada gfx90c.
    assert USER_GPU.vendor == "amd" and USER_GPU.pci_id == "1002:164C" and USER_GPU.architecture == "gfx90c"
    assert USER_GPU.reported_memory_bytes == 2147483648
    other_amd = parse_gpu("Radeon RX 7600", None, None, r"PCI\VEN_1002&DEV_7480&SUBSYS_0")
    assert other_amd.vendor == "amd" and other_amd.architecture is None and other_amd.reported_memory_bytes is None
    assert parse_gpu("GeForce", None, 0, r"PCI\VEN_10DE&DEV_2504").vendor == "nvidia"
    assert parse_gpu("Basic Display", None, None, None).pci_id is None


def test_windows_11_label():
    assert os_label("Windows", "10", "10.0.26200") == "Windows 11 (10.0.26200)"
    assert os_label("Windows", "10", "10.0.19045") == "Windows 10 (10.0.19045)"


def test_backends_never_claim_an_unvalidated_gpu(fake_applio):
    statuses = by_id(list_supported_backends(hardware(USER_GPU)))
    assert statuses["cpu"].state == "available"
    assert statuses["amd_gpu"].state == "unsupported" and "gfx90c" in statuses["amd_gpu"].detail
    assert statuses["directml"].state == "unsupported" and "DirectML" in statuses["directml"].detail

    other = parse_gpu("Radeon RX 7600", None, None, r"PCI\VEN_1002&DEV_7480&SUBSYS_0")
    assert by_id(list_supported_backends(hardware(other)))["amd_gpu"].state == "unsupported"
    assert "No se detectó" in by_id(list_supported_backends(hardware()))["amd_gpu"].detail
    assert by_id(list_supported_backends(hardware(), failed={"cpu"}))["cpu"].state == "failed"


def test_compute_route_and_backend_choice(client, fake_applio, monkeypatch):
    monkeypatch.setattr("app.api_v1.detect_hardware", lambda: hardware(USER_GPU))
    info = client.get("/v1/compute").json()
    assert info["selected"] == "cpu" and info["report"] is None and info["diagnostics_job"] is None
    assert info["hardware"]["gpus"][0]["architecture"] == "gfx90c"
    assert [b["id"] for b in info["backends"]] == ["cpu", "amd_gpu", "directml"]

    # No se puede elegir un backend no disponible.
    refused = client.post("/v1/compute/backend", json={"backend": "amd_gpu"})
    assert refused.status_code == 409 and "gfx90c" in refused.json()["detail"]
    assert client.post("/v1/compute/backend", json={"backend": "cuda"}).status_code == 422
    assert client.post("/v1/compute/backend", json={"backend": "cpu"}).json()["selected"] == "cpu"


def run(client):
    response = client.post("/v1/compute/diagnostics")
    assert response.status_code == 202, response.json()
    job, _ = wait_for(client, response.json()["diagnostics_job"]["id"], lambda j: j["status"] in FINAL, timeout=120)
    return job, client.get("/v1/compute").json()


def test_diagnostics_measures_the_same_conversion(client, ready_model, isolated_data_dir, monkeypatch):
    job, info = run(client)
    assert job["status"] == "succeeded", job
    report = json.loads((isolated_data_dir / "hardware_report.json").read_text("utf-8"))
    assert report == info["report"] and info["diagnostics_job"]["id"] == job["id"]
    assert report["model"]["id"] == ready_model["id"]
    # Solo se mide lo disponible (la CPU); la GPU queda documentada con su motivo.
    [measure] = report["measurements"]
    assert measure["backend"] == "cpu" and measure["ok"] is True
    assert measure["seconds"] > 0 and measure["audio_seconds"] == 10
    assert measure["output_seconds"] == measure["audio_seconds"] or abs(measure["output_seconds"] - 10) < 0.2
    assert {b["id"] for b in report["backends"]} == {"cpu", "amd_gpu", "directml"}
    assert not (isolated_data_dir / "temp" / "diagnostics").exists() or not any(
        (isolated_data_dir / "temp" / "diagnostics").iterdir()
    )

    # Si la medición falla, el backend queda "failed" y no se puede elegir.
    monkeypatch.setenv("FAKE_APPLIO_INFER_FAIL", "1")
    job, info = run(client)
    assert job["status"] == "succeeded"
    assert info["report"]["measurements"][0]["ok"] is False
    assert {b["id"]: b["state"] for b in info["backends"]}["cpu"] == "failed"
    assert client.post("/v1/compute/backend", json={"backend": "cpu"}).status_code == 409


def test_diagnostics_without_a_model(client, fake_applio, isolated_data_dir):
    job, info = run(client)
    assert job["status"] == "succeeded"
    assert info["report"]["measurements"] == [] and "modelo Listo" in info["report"]["note"]
