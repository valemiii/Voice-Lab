"""Paso 17: escenario completo contra el servicio real (lo automatizable de la prueba de la usuaria).

abrir -> crear proyecto -> importar -> preparar -> extraer -> entrenar -> exportar -> Mis modelos
-> convertir un audio externo -> cerrar y abrir -> el modelo y el historial siguen -> originales
intactos. Además: audio corrupto, modelo inválido, cancelar un trabajo y matar el proceso Python.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

from conftest import REAL_APPLIO, make_audio, process_alive, wait_dead, wait_job

EPOCHS = 1 if REAL_APPLIO else 2


def fingerprint(path: Path) -> tuple[str, int, int]:
    return hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size, path.stat().st_mtime_ns


def ok(response, expected=(200, 201, 202, 204)):
    assert response.status_code in expected, (response.status_code, response.text)
    return None if response.status_code == 204 else response.json()


def build_model(client, sources: list[Path]):
    """Proyecto -> dataset -> importar -> preparar -> extraer -> entrenar -> exportar."""
    project = ok(client.post("/v1/projects", json={"name": "Mi voz"}))
    dataset = ok(client.post("/v1/datasets", json={"project_id": project["id"], "name": "Sesión 1"}))
    for source in sources:
        ok(client.post(f"/v1/datasets/{dataset['id']}/files", json={"path": str(source)}))

    experiment = ok(client.post(f"/v1/datasets/{dataset['id']}/experiments", json={"sample_rate": 40000}))
    assert wait_job(client, experiment["job"]["id"])["status"] == "succeeded"
    extracted = ok(client.post(f"/v1/experiments/{experiment['id']}/extract", json={"f0_method": "rmvpe"}))
    assert wait_job(client, extracted["extract_job"]["id"])["status"] == "succeeded"

    body = {"name": "Prueba", "total_epoch": EPOCHS, "batch_size": 2, "save_every_epoch": 1, "resume": False}
    training = ok(client.post(f"/v1/experiments/{experiment['id']}/trainings", json=body))
    assert wait_job(client, training["job"]["id"], timeout=1800)["status"] == "succeeded"

    model = ok(client.post(f"/v1/trainings/{training['id']}/export", json={"name": "Mi voz"}))
    assert wait_job(client, model["job"]["id"])["status"] == "succeeded"
    return project, dataset, experiment, training, ok(client.get(f"/v1/models/{model['id']}"))


def test_full_flow_survives_restart(service, tmp_path):
    client = service.start()
    sources = [
        make_audio(tmp_path / "uno.wav", "sine=frequency=220:duration=4", "-ar", "44100"),
        make_audio(tmp_path / "dos.mp3", "sine=frequency=330:duration=3", "-c:a", "libmp3lame"),
        make_audio(tmp_path / "tres.m4a", "sine=frequency=440:duration=3", "-c:a", "aac"),
    ]
    external = make_audio(tmp_path / "externo.flac", "sine=frequency=262:duration=3")
    originals = {path: fingerprint(path) for path in [*sources, external]}

    project, dataset, experiment, training, model = build_model(client, sources)
    assert model["status"] == "ready" and model["metadata"]["applio"]["epochs"] == EPOCHS

    # Audio corrupto: se rechaza al importar y al convertir, sin copiar nada.
    corrupt = tmp_path / "corrupto.wav"
    corrupt.write_bytes(b"RIFF" + bytes(64))
    assert client.post(f"/v1/datasets/{dataset['id']}/files", json={"path": str(corrupt)}).status_code == 422
    convert_body = {"model_id": model["id"], "source_path": str(corrupt)}
    assert client.post("/v1/conversions", json=convert_body).status_code == 422

    # Convertir un audio externo con el modelo.
    conversion = ok(client.post("/v1/conversions", json={"model_id": model["id"], "source_path": str(external)}))
    assert wait_job(client, conversion["job"]["id"], timeout=900)["status"] == "succeeded"
    conversion = ok(client.get(f"/v1/conversions/{conversion['id']}"))
    output = Path(ok(client.get(f"/v1/conversions/{conversion['id']}/files/output"))["path"])
    assert output.is_file() and conversion["duration_seconds"] == pytest.approx(3.0, abs=0.2)
    output_print = fingerprint(output)
    copies = {f["id"]: f["checksum"] for f in ok(client.get(f"/v1/datasets/{dataset['id']}/files"))}

    # Cerrar la app (el servicio) y volver a abrirla: todo sigue ahí.
    service.close()
    client = service.start()
    assert [p["id"] for p in ok(client.get("/v1/projects"))] == [project["id"]]
    files = ok(client.get(f"/v1/datasets/{dataset['id']}/files"))
    assert {f["id"]: f["checksum"] for f in files} == copies
    for item in files:
        stored = Path(ok(client.get(f"/v1/datasets/{dataset['id']}/files/{item['id']}/location"))["path"])
        assert hashlib.sha256(stored.read_bytes()).hexdigest() == item["checksum"]
    reopened_model = ok(client.get("/v1/models"))
    assert [(m["id"], m["status"]) for m in reopened_model] == [(model["id"], "ready")]
    history = ok(client.get("/v1/conversions"))
    assert [(c["id"], c["job"]["status"]) for c in history] == [(conversion["id"], "succeeded")]
    assert history[0]["output_path"] == conversion["output_path"] and fingerprint(output) == output_print
    assert ok(client.get(f"/v1/trainings/{training['id']}"))["exported_model_id"] == model["id"]
    # Los originales de la usuaria no cambiaron en todo el recorrido.
    assert {path: fingerprint(path) for path in originals} == originals

    # Modelo inválido: si su archivo cambia, «Comprobar» lo marca y no se puede convertir con él.
    weights = service.data_dir / "models" / model["id"] / "model.pth"
    weights.write_bytes(weights.read_bytes()[:-10] + b"alterado!!")
    checked = ok(client.post(f"/v1/models/{model['id']}/verify"))
    assert wait_job(client, checked["job"]["id"])["status"] == "failed"
    invalid = ok(client.get(f"/v1/models/{model['id']}"))
    assert invalid["status"] == "invalid" and "model.pth" in invalid["problem"]
    refused = client.post("/v1/conversions", json={"model_id": model["id"], "source_path": str(external)})
    assert refused.status_code == 409


@pytest.mark.skipif(REAL_APPLIO, reason="Usa el Applio simulado para frenar el entrenamiento a voluntad")
def test_cancel_and_kill_leave_no_processes(service, tmp_path):
    pidfile = tmp_path / "applio-pids.txt"
    client = service.start(FAKE_APPLIO_BATCH_SLEEP="0.5", FAKE_APPLIO_PIDFILE=str(pidfile))
    source = make_audio(tmp_path / "voz.wav", "sine=frequency=220:duration=4")
    original = fingerprint(source)
    project = ok(client.post("/v1/projects", json={"name": "Mi voz"}))
    dataset = ok(client.post("/v1/datasets", json={"project_id": project["id"], "name": "Sesión"}))
    ok(client.post(f"/v1/datasets/{dataset['id']}/files", json={"path": str(source)}))
    experiment = ok(client.post(f"/v1/datasets/{dataset['id']}/experiments", json={"sample_rate": 40000}))
    assert wait_job(client, experiment["job"]["id"])["status"] == "succeeded"
    extracted = ok(client.post(f"/v1/experiments/{experiment['id']}/extract", json={"f0_method": "rmvpe"}))
    assert wait_job(client, extracted["extract_job"]["id"])["status"] == "succeeded"

    def train_until_running():
        pidfile.write_text("")
        body = {"name": "Larga", "total_epoch": 50, "batch_size": 2, "save_every_epoch": 1, "resume": False}
        training = ok(client.post(f"/v1/experiments/{experiment['id']}/trainings", json=body))
        # Al menos una época terminada (y guardada: se guarda cada época) = más del 2 %.
        wait_job(client, training["job"]["id"], lambda j: (j["progress"] or 0) > 2.5, timeout=60)
        pids = [int(pid) for pid in pidfile.read_text().split()]
        assert pids and all(process_alive(pid) for pid in pids)
        return training, pids

    # Cancelar: el trabajo termina como «Cancelado» y Applio (nieto del servicio) desaparece.
    training, pids = train_until_running()
    ok(client.post(f"/v1/jobs/{training['job']['id']}/cancel"))
    assert wait_job(client, training["job"]["id"], timeout=30)["status"] == "cancelled"
    assert wait_dead(pids) == []

    # Matar el proceso Python a mano con un entrenamiento en curso: Windows termina a sus hijos
    # (Job Object) y, al volver a abrir, el trabajo aparece como interrumpido.
    training, pids = train_until_running()
    service.kill()
    assert wait_dead(pids) == [], "Quedaron procesos de Applio tras matar el servicio"
    client = service.start()
    job = ok(client.get(f"/v1/jobs/{training['job']['id']}"))
    assert job["status"] == "failed" and job["error_code"] == "interrupted"
    # Lo guardado sigue sirviendo: se puede continuar desde la última época.
    plan = ok(client.get(f"/v1/experiments/{experiment['id']}/training-plan?total_epoch=50&save_every_epoch=1"))
    assert plan["can_resume"] is True and plan["resume_from_epoch"] >= 1
    assert fingerprint(source) == original


def test_service_pid_is_the_real_process(service):
    """El venv de Windows usa un lanzador: el PID de /health es el del servicio, no el del lanzador."""
    service.start()
    assert service.pid is not None and process_alive(service.pid)
    service.close()
    assert not process_alive(service.pid)
    leftover = subprocess.run(["tasklist", "/FI", f"PID eq {service.pid}"], capture_output=True, text=True)
    assert str(service.pid) not in leftover.stdout
