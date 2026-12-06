"""Paso 19 (Función A): texto -> voz base de Piper -> conversión con el modelo -> WAV final.

Piper y Applio simulados (tests/test_tts.py y tests/test_prepare.py): Piper escribe 1 s de audio
por fragmento y Applio copia la entrada en la salida.
"""

import json

import pytest

from app.engines.tts.piper_adapter import normalize_text
from app.jobs.tts import split_text
from tests.test_convert import ready_model  # noqa: F401 - fixture
from tests.test_jobs import wait_for
from tests.test_prepare import (  # noqa: F401 - fixtures
    dataset_with_files,
    fake_applio,
    pytestmark,
)
from tests.test_tts import calls, fake_piper, synthesize, wait_tts  # noqa: F401 - fixtures

LONG_TEXT = " ".join(
    f"Esta es la frase número {n}, que sirve para probar que un texto largo se divide por frases sin perder nada."
    for n in range(1, 10)
)


def test_split_text_by_sentences():
    assert split_text("  Hola.   ¿Qué tal?  ") == ["Hola. ¿Qué tal?"]
    assert split_text("") == []

    chunks = split_text(LONG_TEXT)
    assert len(chunks) == 3
    assert all(len(chunk) <= 400 for chunk in chunks)
    assert all(chunk.endswith(".") for chunk in chunks)  # se corta entre frases
    assert " ".join(chunks) == normalize_text(LONG_TEXT)

    # Una frase sin puntos más larga que el límite se corta en una coma o en un espacio.
    sentence = ", ".join(["palabra " * 6] * 12).strip()
    chunks = split_text(sentence, max_chars=100)
    assert all(len(chunk) <= 100 for chunk in chunks) and len(chunks) > 1
    assert " ".join(chunks) == normalize_text(sentence)
    assert split_text("x" * 250, max_chars=100) == ["x" * 100, "x" * 100, "x" * 50]


def test_text_with_my_model(client, fake_piper, ready_model, isolated_data_dir):
    created = synthesize(
        client,
        text=LONG_TEXT,
        sentence_silence=0.5,
        model_id=ready_model["id"],
        conversion={"pitch": 5, "f0_method": "fcpe", "index_rate": 0.5},
    )
    assert created["model_id"] == ready_model["id"] and created["model_name"] == "Mi voz"
    job, synthesis = wait_tts(client, created, timeout=120)
    assert job["status"] == "succeeded", job
    assert job["progress"] == 100

    # Piper leyó los 3 fragmentos en orden, sin perder texto, cada uno desde un archivo.
    texts = [call["text"].strip() for call in calls(fake_piper)]
    assert texts == split_text(LONG_TEXT) and len(texts) == 3

    folder = isolated_data_dir / "outputs" / "tts" / synthesis["id"]
    final = "Esta es la frase número 1 que sirve - Mi voz.wav"
    assert sorted(p.name for p in folder.iterdir()) == sorted([final, "speech.wav", "tts.json"])
    assert synthesis["output_path"] == f"outputs/tts/{synthesis['id']}/{final}"
    result = json.loads((folder / "tts.json").read_text("utf-8"))
    assert result == synthesis["result"]
    assert result["chunks"] == 3
    # 3 fragmentos de 1 s + 2 pausas de 0,5 s, en la voz base y en el resultado.
    assert result["base"]["duration_seconds"] == pytest.approx(4.0, abs=0.1)
    assert result["output"]["duration_seconds"] == pytest.approx(4.0, abs=0.1)
    assert result["conversion"]["parameters"] == {
        "pitch": 5,
        "f0_method": "fcpe",
        "index_rate": 0.5,
        "protect": 0.33,
        "volume_envelope": 1.0,
        "embedder": "contentvec",
    }
    assert result["conversion"]["model"]["id"] == ready_model["id"]
    assert result["conversion"]["model"]["model_sha256"] == ready_model["metadata"]["files"]["model.pth"]["sha256"]
    assert synthesis["parameters"]["conversion"]["pitch"] == 5

    log = (isolated_data_dir / "logs" / "jobs" / f"{job['id']}.log").read_text("utf-8")
    assert log.count("Converting audio") == 3 and "--pitch 5" in log and "--f0-method fcpe" in log

    # Escuchar el resultado y la voz base por separado.
    base_url = f"/v1/tts/{synthesis['id']}/file"
    assert client.get(base_url).json()["path"] == str(folder / final)
    assert client.get(f"{base_url}?which=base").json()["path"] == str(folder / "speech.wav")
    assert client.get(f"{base_url}?which=otro").status_code == 422


def test_base_voice_only_has_no_separate_base(client, fake_piper, isolated_data_dir):
    job, synthesis = wait_tts(client, synthesize(client, text="Solo la voz base."))
    assert job["status"] == "succeeded"
    assert synthesis["model_id"] is None and synthesis["model_name"] is None
    assert client.get(f"/v1/tts/{synthesis['id']}/file?which=base").status_code == 404
    assert client.get(f"/v1/tts/{synthesis['id']}/file").status_code == 200


def test_says_which_part_failed(client, fake_piper, ready_model, isolated_data_dir, monkeypatch):
    # Falla Piper (voz base).
    job, synthesis = wait_tts(client, synthesize(client, text="Esto FALLA en Piper.", model_id=ready_model["id"]))
    assert job["status"] == "failed" and job["error_code"] == "tts:engine_failed"
    assert synthesis["failed_stage"] == "tts"
    assert job["error_message"].startswith("Falló la voz base (Piper)")
    assert not (isolated_data_dir / "outputs" / "tts" / synthesis["id"]).exists()

    # Falla Applio (conversión): no queda ningún audio, ni siquiera la voz base.
    monkeypatch.setenv("FAKE_APPLIO_INFER_FAIL", "1")
    job, synthesis = wait_tts(client, synthesize(client, text="Hola.", model_id=ready_model["id"]))
    assert job["status"] == "failed" and job["error_code"] == "conversion:convert_failed"
    assert synthesis["failed_stage"] == "conversion" and synthesis["output_path"] is None
    assert job["error_message"].startswith("Falló la conversión con tu modelo (Applio)")
    assert not (isolated_data_dir / "outputs" / "tts" / synthesis["id"]).exists()
    assert client.get(f"/v1/tts/{synthesis['id']}/file").status_code == 404
    monkeypatch.delenv("FAKE_APPLIO_INFER_FAIL")

    # Applio sale bien pero no escribe nada.
    monkeypatch.setenv("FAKE_APPLIO_INFER_SILENT", "1")
    job, synthesis = wait_tts(client, synthesize(client, text="Hola.", model_id=ready_model["id"]))
    assert job["error_code"].startswith("conversion:") and synthesis["failed_stage"] == "conversion"
    monkeypatch.delenv("FAKE_APPLIO_INFER_SILENT")

    # El modelo cambió después de exportarlo.
    (isolated_data_dir / "models" / ready_model["id"] / "model.index").write_bytes(b"alterado")
    job, synthesis = wait_tts(client, synthesize(client, text="Hola.", model_id=ready_model["id"]))
    assert job["error_code"] == "conversion:invalid_model" and synthesis["failed_stage"] == "conversion"


def test_text_with_model_can_be_cancelled(client, fake_piper, ready_model, isolated_data_dir, monkeypatch):
    monkeypatch.setenv("FAKE_APPLIO_SLEEP", "30")
    created = synthesize(client, text="Hola.", model_id=ready_model["id"])
    wait_for(client, created["job"]["id"], lambda j: j["current_stage"] == "Convirtiendo", timeout=60)
    assert client.post(f"/v1/jobs/{created['job']['id']}/cancel").status_code == 200
    job, synthesis = wait_tts(client, created, timeout=30)
    assert job["status"] == "cancelled" and synthesis["failed_stage"] is None
    assert not (isolated_data_dir / "outputs" / "tts" / created["id"]).exists()


def test_text_with_model_validation(client, fake_piper, ready_model, isolated_data_dir):
    missing = "00000000-0000-4000-8000-000000000000"
    synthesize(client, expected_status=404, text="Hola.", model_id=missing)
    for conversion in ({"pitch": 25}, {"pitch": 1.5}, {"index_rate": 2}, {"f0_method": "otro"}, {"extra": 1}):
        synthesize(client, expected_status=422, text="Hola.", model_id=ready_model["id"], conversion=conversion)
    (isolated_data_dir / "models" / ready_model["id"] / "model.pth").unlink()
    detail = synthesize(client, expected_status=409, text="Hola.", model_id=ready_model["id"])
    assert "Faltan archivos" in detail["detail"]
    assert client.get("/v1/tts").json() == []


def test_deleting_the_model_keeps_the_text_history(client, fake_piper, ready_model):
    job, synthesis = wait_tts(client, synthesize(client, text="Hola.", model_id=ready_model["id"]))
    assert job["status"] == "succeeded"
    assert client.delete(f"/v1/models/{ready_model['id']}").status_code == 204
    kept = client.get(f"/v1/tts/{synthesis['id']}").json()
    assert kept["model_id"] is None and kept["model_name"] == "Mi voz" and kept["output_path"]
