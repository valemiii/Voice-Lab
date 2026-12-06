"""Paso 18: texto a voz con una voz base de Piper (Piper simulado y real)."""

import hashlib
import json
import sys
import textwrap
import wave

import pytest

from app.engines.tts.piper_adapter import PiperNotInstalled, locate_piper
from tests.test_jobs import FINAL, wait_for
from tests.test_prepare import pytestmark  # noqa: F401 - requiere FFmpeg (ffprobe valida el resultado)

# Piper falso: un paquete `piper` que se ejecuta con `python -m piper` desde la carpeta del motor.
# Registra sus argumentos y el texto leído, y escribe un WAV de 22 050 Hz.
FAKE_MAIN = textwrap.dedent(
    """
    import argparse, json, math, struct, sys, time, wave
    from pathlib import Path
    parser = argparse.ArgumentParser()
    for flag in ("-m", "-c", "-i", "-f", "-s", "--length-scale", "--sentence-silence"):
        parser.add_argument(flag)
    args, unknown = parser.parse_known_args()
    text = Path(args.i).read_text(encoding="utf-8")
    log = Path(__file__).resolve().parents[1] / "calls.jsonl"
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"argv": sys.argv[1:], "text": text, "unknown": unknown}) + "\\n")
    print("cargando voz", args.m, flush=True)
    if "FALLA" in text:
        print("error simulado", flush=True)
        sys.exit(3)
    if "LENTO" in text:
        time.sleep(60)
    if "MUDO" in text:
        sys.exit(0)
    frames = 22050
    with wave.open(args.f, "wb") as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(22050)
        out.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 10))) for i in range(frames)))
    """
)


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def fake_piper(tmp_path, monkeypatch):
    base = tmp_path / "piper-engine"
    (base / "piper").mkdir(parents=True)
    (base / "piper" / "__init__.py").write_text("", encoding="utf-8")
    (base / "piper" / "__main__.py").write_text(FAKE_MAIN, encoding="utf-8")
    voices = base / "runtime" / "voices"
    voices.mkdir(parents=True)
    (voices / "es_ES-prueba-medium.onnx").write_bytes(b"modelo falso")
    config = {"audio": {"sample_rate": 22050, "quality": "medium"}, "num_speakers": 2}
    (voices / "es_ES-prueba-medium.onnx.json").write_text(json.dumps(config), encoding="utf-8")
    catalog = {
        "source": "https://example.invalid/voices",
        "revision": "0" * 40,
        "voices": [
            {
                "id": "es_ES-prueba-medium",
                "label": "Prueba (España)",
                "language": "es_ES",
                "license": "CC0",
                "files": {
                    "model": {"path": "es/es_ES-prueba-medium.onnx", "sha256": _sha256(voices / "es_ES-prueba-medium.onnx")},
                    "config": {
                        "path": "es/es_ES-prueba-medium.onnx.json",
                        "sha256": _sha256(voices / "es_ES-prueba-medium.onnx.json"),
                    },
                },
            },
            {
                "id": "es_MX-ausente-medium",
                "label": "Ausente (México)",
                "language": "es_MX",
                "license": "Unlicense",
                "files": {
                    "model": {"path": "es/es_MX-ausente-medium.onnx", "sha256": "0" * 64},
                    "config": {"path": "es/es_MX-ausente-medium.onnx.json", "sha256": "0" * 64},
                },
            },
        ],
    }
    (base / "voices.json").write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setenv("VOICELAB_PIPER_DIR", str(base))
    monkeypatch.setenv("VOICELAB_PIPER_PYTHON", sys.executable)
    return base


def calls(base):
    path = base / "calls.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def synthesize(client, expected_status=202, **body):
    body = {"voice_id": "es_ES-prueba-medium", **body}
    response = client.post("/v1/tts", json=body)
    assert response.status_code == expected_status, response.json()
    return response.json()


def wait_tts(client, synthesis, timeout=60):
    job, _ = wait_for(client, synthesis["job"]["id"], lambda j: j["status"] in FINAL, timeout=timeout)
    return job, client.get(f"/v1/tts/{synthesis['id']}").json()


def test_voices_list_license_and_installation(client, fake_piper):
    data = client.get("/v1/tts/voices").json()
    assert data["engine"] == "piper" and data["device"] == "cpu"
    voices = {voice["id"]: voice for voice in data["voices"]}
    assert voices["es_ES-prueba-medium"]["installed"] is True
    assert voices["es_ES-prueba-medium"]["speakers"] == 2 and voices["es_ES-prueba-medium"]["sample_rate"] == 22050
    assert voices["es_ES-prueba-medium"]["license"] == "CC0"
    assert voices["es_MX-ausente-medium"]["installed"] is False
    assert "setup_piper" in voices["es_MX-ausente-medium"]["problem"]


def test_synthesize_text(client, fake_piper, isolated_data_dir):
    text = "  Hola, ¿qué tal?\n\nMañana    es otro día.  "
    created = synthesize(client, text=text, speaker=1, length_scale=1.2, sentence_silence=0.4)
    assert created["text"] == "Hola, ¿qué tal? Mañana es otro día."
    job, synthesis = wait_tts(client, created)
    assert job["status"] == "succeeded", job

    folder = isolated_data_dir / "outputs" / "tts" / created["id"]
    assert sorted(p.name for p in folder.iterdir()) == ["speech.wav", "tts.json"]  # sin el .txt temporal
    result = synthesis["result"]
    assert result["engine"] == "piper" and result["device"] == "cpu"
    assert result["voice"] == {"id": "es_ES-prueba-medium", "label": "Prueba (España)", "language": "es_ES", "license": "CC0"}
    assert result["settings"] == {"speaker": 1, "length_scale": 1.2, "sentence_silence": 0.4}
    assert result["output"]["sample_rate"] == 22050 and result["output"]["duration_seconds"] == pytest.approx(1, abs=0.05)
    assert result["output"]["sha256"] == _sha256(folder / "speech.wav")
    assert synthesis["output_path"] == f"outputs/tts/{created['id']}/speech.wav"

    # El texto llega por archivo UTF-8, nunca como argumento (Piper leería un argumento extra como texto).
    (call,) = calls(fake_piper)
    assert call["text"] == "Hola, ¿qué tal? Mañana es otro día.\n"
    assert call["unknown"] == [] and not any("Hola" in arg for arg in call["argv"])
    assert call["argv"][call["argv"].index("--length-scale") + 1] == "1.2"
    assert call["argv"][call["argv"].index("--sentence-silence") + 1] == "0.4"
    assert call["argv"][call["argv"].index("-s") + 1] == "1"

    location = client.get(f"/v1/tts/{created['id']}/file").json()["path"]
    assert location.endswith("speech.wav")
    assert [item["id"] for item in client.get("/v1/tts").json()] == [created["id"]]


def test_default_length_scale_is_the_voice_one(client, fake_piper):
    job, _ = wait_tts(client, synthesize(client, text="Hola."))
    assert job["status"] == "succeeded", job
    assert "--length-scale" not in calls(fake_piper)[0]["argv"]


@pytest.mark.parametrize(
    ("text", "code"),
    [("Esto FALLA.", "engine_failed"), ("Esto queda MUDO.", "no_output")],
)
def test_engine_failure_leaves_nothing(client, fake_piper, isolated_data_dir, text, code):
    created = synthesize(client, text=text)
    job, synthesis = wait_tts(client, created)
    assert job["status"] == "failed" and job["error_code"] == code, job
    assert synthesis["output_path"] is None
    assert not (isolated_data_dir / "outputs" / "tts" / created["id"]).exists()
    assert client.get(f"/v1/tts/{created['id']}/file").status_code == 404


def test_altered_voice_is_rejected(client, fake_piper, isolated_data_dir):
    (fake_piper / "runtime" / "voices" / "es_ES-prueba-medium.onnx").write_bytes(b"otro modelo")
    job, _ = wait_tts(client, synthesize(client, text="Hola."))
    assert job["status"] == "failed" and job["error_code"] == "voice_changed", job
    assert calls(fake_piper) == []  # Piper ni se llegó a ejecutar


def test_cancel_synthesis(client, fake_piper, isolated_data_dir):
    created = synthesize(client, text="Esto va LENTO.")
    wait_for(client, created["job"]["id"], lambda j: j["status"] == "running" and calls(fake_piper), timeout=30)
    client.post(f"/v1/jobs/{created['job']['id']}/cancel")
    job, _ = wait_tts(client, created, timeout=30)
    assert job["status"] == "cancelled", job
    assert not (isolated_data_dir / "outputs" / "tts" / created["id"]).exists()


def test_validation(client, fake_piper):
    assert synthesize(client, 404, voice_id="es_AR-nadie-low", text="Hola")["detail"]
    assert "setup_piper" in synthesize(client, 409, voice_id="es_MX-ausente-medium", text="Hola")["detail"]
    synthesize(client, 422, text="   ")
    synthesize(client, 422, text="x" * 5001)
    synthesize(client, 422, text="Hola", length_scale=3)
    synthesize(client, 422, text="Hola", sentence_silence=-1)
    synthesize(client, 422, text="Hola", speaker=2)  # la voz tiene 2 hablantes: 0 y 1
    synthesize(client, 422, text="Hola", voice_id="../../etc")
    synthesize(client, 422, text="Hola", extra="no")
    assert client.get("/v1/tts/00000000-0000-0000-0000-000000000000").status_code == 404
    assert calls(fake_piper) == []


def test_without_piper_returns_503(client, tmp_path, monkeypatch):
    monkeypatch.setenv("VOICELAB_PIPER_DIR", str(tmp_path / "no-existe"))
    assert client.get("/v1/tts/voices").status_code == 503
    assert client.post("/v1/tts", json={"voice_id": "es_ES-davefx-medium", "text": "Hola"}).status_code == 503


def _real_piper_available():
    try:
        locate_piper()
        return True
    except PiperNotInstalled:
        return False


@pytest.mark.skipif(not _real_piper_available(), reason="Piper no instalado (scripts/setup_piper.ps1)")
@pytest.mark.parametrize("voice_id", ["es_ES-davefx-medium", "es_MX-ald-medium"])
def test_synthesize_with_real_piper(client, isolated_data_dir, voice_id):
    voices = {voice["id"]: voice for voice in client.get("/v1/tts/voices").json()["voices"]}
    assert voices[voice_id]["installed"], voices[voice_id]
    created = synthesize(client, voice_id=voice_id, text="Hola. Esto es una prueba de Voice Lab, con eñes y tildes.")
    job, synthesis = wait_tts(client, created, timeout=120)
    assert job["status"] == "succeeded", job
    path = isolated_data_dir / "outputs" / "tts" / created["id"] / "speech.wav"
    with wave.open(str(path)) as audio:
        assert audio.getframerate() == 22050 and audio.getnchannels() == 1
        assert audio.getnframes() / audio.getframerate() > 2
    assert synthesis["result"]["engine_version"] == "1.8.0"
