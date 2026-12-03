"""Paso 13: preparar un dataset con Applio (simulado para rapidez y real si está instalado)."""

import json
import shutil
import subprocess
import sys
import textwrap

import pytest

from app.engines.applio import ApplioNotInstalled, locate_applio
from app.jobs.prepare import wav_duration_seconds
from tests.test_jobs import FINAL, wait_for

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FFMPEG or not shutil.which("ffprobe"), reason="FFmpeg no instalado")

# Applio falso: imita la estructura de salida de `core.py preprocess` (sliced_audios/0_<idx0>_<idx1>.wav).
FAKE_CORE = textwrap.dedent(
    """
    import os, shutil, sys, time
    args = sys.argv[1:]
    command = args[0]
    opts = dict(zip(args[1::2], args[2::2]))
    print("argumentos", " ".join(args), flush=True)
    if os.environ.get("FAKE_APPLIO_PIDFILE"):
        # Para comprobar que no quedan procesos de Applio tras cancelar o matar el servicio.
        open(os.environ["FAKE_APPLIO_PIDFILE"], "a").write(f"{os.getpid()} ")
    if os.environ.get("FAKE_APPLIO_SLEEP"):
        time.sleep(float(os.environ["FAKE_APPLIO_SLEEP"]))
    if command == "model-information":
        # Imita rvc/train/process/model_information.py (incluido el salto que falta antes de Hash).
        data = open(opts["--pth-path"], "rb").read().decode("utf-8", "replace").split()
        if len(data) != 4 or data[0] != "pesos":
            print("RuntimeError: Could not read checkpoint (file may be corrupted)", flush=True)
            sys.exit(1)
        _, epoch, step, rate = data
        print(f"Loaded model from {opts['--pth-path']}", flush=True)
        for line in ("Model Name: model", "Model Creator: None", f"Epochs: {epoch}", f"Steps: {step}",
                     "Vocoder: HiFi-GAN", f"Sampling Rate: {rate}", "Dataset Length: 00:00:07",
                     "Creation Date: 2026-12-02 11:20:26", "Embedder Model: contentvec",
                     f"Max Speakers ID: 1Hash: {int(epoch):064x}"):
            print(line, flush=True)
        sys.exit(0)
    if command == "infer":
        # Imita core.py infer: si falla, excepción (código 1); si va bien, el aviso final de rvc/infer/infer.py.
        if os.environ.get("FAKE_APPLIO_INFER_FAIL"):
            print("Traceback (most recent call last):", flush=True)
            print("RuntimeError: fallo simulado", flush=True)
            sys.exit(1)
        if os.environ.get("FAKE_APPLIO_INFER_SILENT"):
            sys.exit(0)  # sale bien pero sin escribir nada
        print(f"Converting audio '{opts['--input-path']}'...", flush=True)
        shutil.copy(opts["--input-path"], opts["--output-path"])
        print(f"Conversion completed at '{opts['--output-path']}' in 0.42 seconds.", flush=True)
        sys.exit(0)
    model = os.path.join(os.environ["APPLIO_LOGS_DIR"], opts["--model-name"])
    if command == "index":
        if os.environ.get("FAKE_APPLIO_INDEX_FAIL"):
            print("Index generation failed for model model.", flush=True)
            sys.exit(0)
        open(os.path.join(model, "model.index"), "wb").write(b"indice nuevo")
        print("Index file for model model generated successfully.", flush=True)
        sys.exit(0)
    if command == "train":
        # Imita la salida real de rvc/train/train.py (barra por lotes y resumen por época).
        flags = {a for a in args if a in ("--cleanup", "--save-only-latest", "--pretrained")}
        values = {k: v for k, v in zip(args, args[1:]) if k.startswith("--") and k not in flags}
        total, save = int(values["--total-epoch"]), int(values["--save-every-epoch"])
        rate = values["--sample-rate"]
        g_path, d_path = os.path.join(model, "G_2333333.pth"), os.path.join(model, "D_2333333.pth")
        if "--cleanup" in flags:
            for path in (g_path, d_path):
                if os.path.exists(path):
                    os.remove(path)
        start = int(open(g_path).read()) + 1 if os.path.exists(g_path) else 1
        if os.environ.get("FAKE_APPLIO_TRAIN_FAIL"):
            print("Training failed for model model. Please check the console logs.", flush=True)
            sys.exit(0)
        print("Training with CPU, this will take a long time.", flush=True)
        step = (start - 1) * 3
        for epoch in range(start, total + 1):
            for batch in range(1, 4):
                time.sleep(float(os.environ.get("FAKE_APPLIO_BATCH_SLEEP", "0")))
                step += 1
                print(f"epoch={epoch} | step={step} |  33%|###| batch={batch}/3 [00:01<00:02, 1.0it/s]", flush=True)
            print(f"model | epoch={epoch} | step={step} | time=12:00:00 | training_speed=0:00:01", flush=True)
            if epoch % save == 0:
                open(g_path, "w").write(str(epoch))
                open(d_path, "w").write(str(epoch))
                open(os.path.join(model, f"model_{epoch}e_{step}s.pth"), "w").write(f"pesos {epoch} {step} {rate}")
        if total % save:
            open(os.path.join(model, f"model_{total}e_{step}s.pth"), "w").write(f"pesos {total} {step} {rate}")
        print(f"Training has been successfully completed with {total} epoch, {step} steps and 1.0 loss gen.", flush=True)
        open(os.path.join(model, "model.index"), "wb").write(b"indice")
        print("Index file for model generated successfully.", flush=True)
        sys.exit(0)
    if command == "extract":
        if os.environ.get("FAKE_APPLIO_EXTRACT_FAIL"):
            print("ERROR: Feature extraction failed", flush=True)
            sys.exit(0)  # core.py sale con 0 aunque el script falle
        names = sorted(os.listdir(os.path.join(model, "sliced_audios")))
        print("Starting pitch extraction on cpu using " + opts["--f0-method"], flush=True)
        for folder, suffix in (("f0", ".wav.npy"), ("f0_voiced", ".wav.npy"), ("extracted", ".npy")):
            os.makedirs(os.path.join(model, folder), exist_ok=True)
            for name in names:
                open(os.path.join(model, folder, name[:-4] + suffix), "wb").write(b"x")
        print("Starting embedding extraction with 1 cores on cpu...", flush=True)
        open(os.path.join(model, "filelist.txt"), "w").write(" ".join(names))
        sys.exit(0)
    assert command == "preprocess", args
    out = os.path.join(model, "sliced_audios")
    os.makedirs(out, exist_ok=True)
    if os.environ.get("FAKE_APPLIO_EMPTY"):
        print("Preprocessing failed", flush=True)
        sys.exit(0)  # Applio real también sale con 0 al fallar
    root = opts["--dataset-path"]
    names = [n for n in next(os.walk(root))[2] if n.lower().endswith((".wav", ".mp3", ".flac", ".ogg"))]
    for idx0, name in enumerate(names):
        for idx1 in range(2):
            shutil.copy(os.path.join(root, name), os.path.join(out, f"0_{idx0}_{idx1}.wav"))
        print(f"{idx0 + 1}/{len(names)} [00:00<00:00]", flush=True)
    """
)


def make(path, source, *args):
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", source, *args, str(path)], check=True)
    return path


@pytest.fixture
def fake_applio(tmp_path, monkeypatch):
    base = tmp_path / "applio"
    (base / "runtime").mkdir(parents=True)
    (base / "runtime" / "core.py").write_text(FAKE_CORE, encoding="utf-8")
    monkeypatch.setenv("VOICELAB_APPLIO_DIR", str(base))
    monkeypatch.setenv("VOICELAB_APPLIO_PYTHON", sys.executable)
    return base


@pytest.fixture
def dataset_with_files(client, tmp_path):
    project = client.post("/v1/projects", json={"name": "Mi voz"}).json()
    dataset = client.post("/v1/datasets", json={"project_id": project["id"], "name": "Sesión 1"}).json()
    sources = [
        make(tmp_path / "uno.wav", "sine=frequency=220:duration=3", "-ar", "44100"),
        make(tmp_path / "dos.mp3", "sine=frequency=330:duration=2", "-c:a", "libmp3lame"),
        make(tmp_path / "tres.m4a", "sine=frequency=440:duration=2", "-c:a", "aac"),
    ]
    url = f"/v1/datasets/{dataset['id']}/files"
    files = [client.post(url, json={"path": str(path)}).json() for path in sources]
    return dataset, files, sources


def prepare(client, dataset_id, **body):
    response = client.post(f"/v1/datasets/{dataset_id}/experiments", json=body)
    assert response.status_code == 202, response.json()
    experiment = response.json()
    job, _ = wait_for(client, experiment["job"]["id"], lambda j: j["status"] in FINAL, timeout=120)
    return experiment, job


def test_prepare_traces_every_segment_and_respects_exclusions(client, fake_applio, dataset_with_files, isolated_data_dir):
    dataset, files, sources = dataset_with_files
    originals_before = [path.read_bytes() for path in sources]
    excluded = files[1]["id"]

    experiment, job = prepare(client, dataset["id"], sample_rate=40000, excluded_file_ids=[excluded])

    assert job["status"] == "succeeded", job
    experiment_dir = isolated_data_dir / "experiments" / experiment["id"]
    manifest = json.loads((experiment_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["engine"]["version"] == "3.7.2"
    assert manifest["preprocess"]["sample_rate"] == 40000
    assert manifest["preprocess"]["noise_reduction"] is False
    assert [entry["original_name"] for entry in manifest["included"]] == ["uno.wav", "tres.m4a"]
    assert manifest["excluded"] == [{"file_id": excluded, "original_name": "dos.mp3", "reason": "Excluida por la usuaria"}]
    included_ids = {files[0]["id"], files[2]["id"]}
    assert len(manifest["segments"]) == 4
    for segment in manifest["segments"]:
        assert segment["source_file_id"] in included_ids
        assert (experiment_dir / segment["path"]).is_file()
        assert len(segment["sha256"]) == 64
    for entry in manifest["included"]:
        assert entry["segments"] == 2
        assert (experiment_dir / "input" / entry["input_name"]).is_file()

    # Las copias se convirtieron a WAV (también la M4A) y nada de la usuaria cambió.
    assert all(path.suffix == ".wav" for path in (experiment_dir / "input").iterdir())
    assert [path.read_bytes() for path in sources] == originals_before

    detail = client.get(f"/v1/experiments/{experiment['id']}").json()
    assert detail["totals"]["segments"] == 4 and detail["totals"]["excluded_files"] == 1
    assert {f["original_name"] for f in detail["files"]} == {"uno.wav", "tres.m4a"}
    listed = client.get(f"/v1/datasets/{dataset['id']}/experiments").json()
    assert [e["id"] for e in listed] == [experiment["id"]]

    log = (isolated_data_dir / "logs" / "jobs" / f"{job['id']}.log").read_text(encoding="utf-8")
    assert "--sample-rate 40000" in log and "--cut-preprocess Automatic" in log


def test_prepare_fails_when_applio_produces_nothing(client, fake_applio, dataset_with_files, monkeypatch):
    monkeypatch.setenv("FAKE_APPLIO_EMPTY", "1")
    dataset, _, _ = dataset_with_files
    experiment, job = prepare(client, dataset["id"])
    assert job["status"] == "failed"
    assert job["error_code"] == "preprocess_failed"
    assert client.get(f"/v1/experiments/{experiment['id']}").json()["totals"] is None


def test_prepare_can_be_cancelled(client, fake_applio, dataset_with_files, monkeypatch):
    monkeypatch.setenv("FAKE_APPLIO_SLEEP", "60")
    dataset, _, _ = dataset_with_files
    experiment = client.post(f"/v1/datasets/{dataset['id']}/experiments", json={}).json()
    job_id = experiment["job"]["id"]
    wait_for(client, job_id, lambda j: j["current_stage"] == "Cortando", timeout=60)
    client.post(f"/v1/jobs/{job_id}/cancel")
    job, _ = wait_for(client, job_id, lambda j: j["status"] in FINAL, timeout=15)
    assert job["status"] == "cancelled"


def test_prepare_validates_input(client, fake_applio, dataset_with_files):
    dataset, files, _ = dataset_with_files
    url = f"/v1/datasets/{dataset['id']}/experiments"
    all_ids = [f["id"] for f in files]
    assert client.post(url, json={"excluded_file_ids": all_ids}).status_code == 422
    assert client.post(url, json={"sample_rate": 44100}).status_code == 422
    other = "00000000-0000-4000-8000-000000000000"
    assert client.post(url, json={"excluded_file_ids": [other]}).status_code == 422
    assert client.post(f"/v1/datasets/{other}/experiments", json={}).status_code == 404


def test_prepare_requires_applio(client, dataset_with_files, tmp_path, monkeypatch):
    monkeypatch.setenv("VOICELAB_APPLIO_DIR", str(tmp_path / "no-existe"))
    monkeypatch.delenv("VOICELAB_APPLIO_PYTHON", raising=False)
    dataset, _, _ = dataset_with_files
    response = client.post(f"/v1/datasets/{dataset['id']}/experiments", json={})
    assert response.status_code == 503
    assert "setup_applio" in response.json()["detail"]


def test_dataset_with_experiment_cannot_be_deleted(client, fake_applio, dataset_with_files):
    dataset, _, _ = dataset_with_files
    prepare(client, dataset["id"])
    assert client.delete(f"/v1/datasets/{dataset['id']}").status_code == 409


def test_wav_duration_reads_float_wav(tmp_path):
    wav = make(tmp_path / "f.wav", "sine=duration=1.5", "-ar", "40000", "-c:a", "pcm_f32le")
    assert wav_duration_seconds(wav) == pytest.approx(1.5, abs=0.01)
    (tmp_path / "x.wav").write_text("nada")
    assert wav_duration_seconds(tmp_path / "x.wav") is None


def _real_applio_available():
    try:
        locate_applio()
        return True
    except ApplioNotInstalled:
        return False


@pytest.mark.skipif(not _real_applio_available(), reason="Applio no instalado (scripts/setup_applio.ps1)")
def test_prepare_with_real_applio(client, dataset_with_files, isolated_data_dir):
    dataset, files, _ = dataset_with_files
    experiment, job = prepare(client, dataset["id"], sample_rate=40000)
    assert job["status"] == "succeeded", job
    manifest = json.loads(
        (isolated_data_dir / "experiments" / experiment["id"] / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["totals"]["segments"] > 0
    assert {s["source_file_id"] for s in manifest["segments"]} <= {f["id"] for f in files}
    model_dir = isolated_data_dir / "experiments" / experiment["id"] / "applio" / "model"
    assert (model_dir / "model_info.json").is_file()
    assert all(s["duration_seconds"] and s["duration_seconds"] <= 3.5 for s in manifest["segments"])
