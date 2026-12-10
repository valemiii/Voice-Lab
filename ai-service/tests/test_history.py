"""Paso 20: historial. Repetir una conversión con otros parámetros y borrar registros sin tocar modelos."""

from tests.test_convert import convert, ready_model, sha256, wait_conversion  # noqa: F401 - fixture
from tests.test_jobs import wait_for
from tests.test_prepare import dataset_with_files, fake_applio, make, pytestmark  # noqa: F401 - fixtures
from tests.test_tts import fake_piper, synthesize, wait_tts  # noqa: F401 - fixture


def test_repeat_conversion_with_other_parameters(client, ready_model, tmp_path, isolated_data_dir):
    source = make(tmp_path / "Mi nota.wav", "sine=duration=1")
    job, first = wait_conversion(client, convert(client, ready_model["id"], source))
    assert job["status"] == "succeeded"
    source.unlink()  # el original de la usuaria ya no existe: se repite desde la copia guardada

    response = client.post(f"/v1/conversions/{first['id']}/repeat", json={"model_id": ready_model["id"], "pitch": 7})
    assert response.status_code == 202, response.json()
    job, second = wait_conversion(client, response.json())
    assert job["status"] == "succeeded"
    assert second["id"] != first["id"] and second["original_name"] == "Mi nota.wav"
    assert second["parameters"]["pitch"] == 7 and second["result"]["parameters"]["pitch"] == 7
    # Copia propia de la entrada, idéntica a la primera.
    first_copy = isolated_data_dir / first["result"]["input"]["stored_path"]
    second_copy = isolated_data_dir / second["result"]["input"]["stored_path"]
    assert first_copy != second_copy and sha256(first_copy) == sha256(second_copy)

    missing = "00000000-0000-4000-8000-000000000000"
    assert client.post(f"/v1/conversions/{missing}/repeat", json={"model_id": ready_model["id"]}).status_code == 404
    assert client.post(f"/v1/conversions/{first['id']}/repeat", json={"model_id": missing}).status_code == 404
    bad = client.post(f"/v1/conversions/{first['id']}/repeat", json={"model_id": ready_model["id"], "pitch": 30})
    assert bad.status_code == 422
    first_copy.unlink()
    gone = client.post(f"/v1/conversions/{first['id']}/repeat", json={"model_id": ready_model["id"]})
    assert gone.status_code == 404 and "copia" in gone.json()["detail"]


def test_delete_conversion_keeps_the_model(client, ready_model, tmp_path, isolated_data_dir):
    source = make(tmp_path / "voz.wav", "sine=duration=1")
    job, conversion = wait_conversion(client, convert(client, ready_model["id"], source))
    assert job["status"] == "succeeded"
    assert (isolated_data_dir / "outputs" / conversion["id"]).is_dir()

    assert client.delete(f"/v1/conversions/{conversion['id']}").status_code == 204
    assert client.get(f"/v1/conversions/{conversion['id']}").status_code == 404
    assert not (isolated_data_dir / "outputs" / conversion["id"]).exists()
    assert not (isolated_data_dir / "inputs" / conversion["id"]).exists()
    assert client.get("/v1/conversions").json() == []
    # El modelo, su carpeta y el audio original de la usuaria siguen ahí.
    assert client.get(f"/v1/models/{ready_model['id']}").json()["status"] == "ready"
    assert (isolated_data_dir / "models" / ready_model["id"] / "model.pth").is_file()
    assert source.is_file()
    assert client.delete(f"/v1/conversions/{conversion['id']}").status_code == 404


def test_cannot_delete_a_running_conversion(client, ready_model, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_APPLIO_SLEEP", "30")
    created = convert(client, ready_model["id"], make(tmp_path / "voz.wav", "sine=duration=1"))
    wait_for(client, created["job"]["id"], lambda j: j["current_stage"] == "Convirtiendo", timeout=60)
    assert client.delete(f"/v1/conversions/{created['id']}").status_code == 409
    client.post(f"/v1/jobs/{created['job']['id']}/cancel")
    job, _ = wait_conversion(client, created, timeout=30)
    assert job["status"] == "cancelled"
    assert client.delete(f"/v1/conversions/{created['id']}").status_code == 204


def test_delete_tts_keeps_the_model(client, fake_piper, ready_model, isolated_data_dir):
    job, synthesis = wait_tts(client, synthesize(client, text="Hola.", model_id=ready_model["id"]), timeout=120)
    assert job["status"] == "succeeded"
    folder = isolated_data_dir / "outputs" / "tts" / synthesis["id"]
    assert folder.is_dir()
    assert client.delete(f"/v1/tts/{synthesis['id']}").status_code == 204
    assert not folder.exists()
    assert client.get(f"/v1/tts/{synthesis['id']}").status_code == 404
    assert client.get("/v1/tts").json() == []
    assert client.get(f"/v1/models/{ready_model['id']}").json()["status"] == "ready"
    assert client.delete(f"/v1/tts/{synthesis['id']}").status_code == 404
