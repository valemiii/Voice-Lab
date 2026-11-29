import subprocess
import sys
import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import load_settings
from app.db import create_db_engine
from app.main import app
from app.models import Job, RunStatus
from tests.conftest import TOKEN

FINAL = {"succeeded", "failed", "cancelled"}


def wait_for(client, job_id, predicate, timeout=30.0):
    deadline = time.monotonic() + timeout
    seen = []
    while time.monotonic() < deadline:
        job = client.get(f"/v1/jobs/{job_id}").json()
        seen.append(job)
        if predicate(job):
            return job, seen
        time.sleep(0.05)
    raise AssertionError(f"Tiempo agotado; último estado: {seen[-1] if seen else None}")


def test_sleep_job_succeeds_with_real_progress_and_log(client, isolated_data_dir):
    created = client.post("/v1/jobs/sleep", json={"seconds": 1})
    assert created.status_code == 202
    job_id = created.json()["id"]
    assert created.json()["status"] in ("queued", "running")

    job, seen = wait_for(client, job_id, lambda j: j["status"] in FINAL)

    assert job["status"] == "succeeded"
    assert job["progress"] == 100
    assert job["started_at"] and job["finished_at"]
    progress_values = [j["progress"] for j in seen if j["status"] == "running" and j["progress"] is not None]
    assert progress_values == sorted(progress_values), "el progreso nunca retrocede"
    assert any(0 < value < 100 for value in progress_values), "hubo progreso intermedio real"
    log = (isolated_data_dir / "logs" / "jobs" / f"{job_id}.log").read_text(encoding="utf-8")
    assert "Paso 4/4" in log and "Trabajo completado" in log


def test_failed_job_reports_code_and_message(client):
    job_id = client.post("/v1/jobs/sleep", json={"seconds": 0.2, "fail": True}).json()["id"]
    job, _ = wait_for(client, job_id, lambda j: j["status"] in FINAL)
    assert job["status"] == "failed"
    assert job["error_code"] == "test_failure"
    assert "simulado" in job["error_message"]


def test_cancel_running_job(client, isolated_data_dir):
    job_id = client.post("/v1/jobs/sleep", json={"seconds": 30}).json()["id"]
    wait_for(client, job_id, lambda j: j["status"] == "running" and (j["progress"] or 0) > 0)

    started = time.monotonic()
    assert client.post(f"/v1/jobs/{job_id}/cancel").status_code == 200
    job, _ = wait_for(client, job_id, lambda j: j["status"] in FINAL, timeout=10)

    assert job["status"] == "cancelled"
    assert job["progress"] < 100
    assert time.monotonic() - started < 5, "la cancelación es inmediata, no espera a que termine"
    log = (isolated_data_dir / "logs" / "jobs" / f"{job_id}.log").read_text(encoding="utf-8")
    assert "cancelado" in log


def test_only_one_heavy_job_runs_and_queued_job_can_be_cancelled(client):
    first = client.post("/v1/jobs/sleep", json={"seconds": 30}).json()["id"]
    second = client.post("/v1/jobs/sleep", json={"seconds": 30}).json()["id"]
    wait_for(client, first, lambda j: j["status"] == "running")
    time.sleep(0.5)
    assert client.get(f"/v1/jobs/{second}").json()["status"] == "queued"

    cancelled = client.post(f"/v1/jobs/{second}/cancel").json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["started_at"] is None

    client.post(f"/v1/jobs/{first}/cancel")
    wait_for(client, first, lambda j: j["status"] in FINAL, timeout=10)
    listed = [job["id"] for job in client.get("/v1/jobs").json()]
    assert set(listed) == {first, second}


def test_queued_job_starts_when_slot_frees(client):
    first = client.post("/v1/jobs/sleep", json={"seconds": 0.5}).json()["id"]
    second = client.post("/v1/jobs/sleep", json={"seconds": 0.5}).json()["id"]
    first_job, _ = wait_for(client, first, lambda j: j["status"] in FINAL)
    second_job, _ = wait_for(client, second, lambda j: j["status"] in FINAL)
    assert first_job["status"] == second_job["status"] == "succeeded"
    assert second_job["started_at"] >= first_job["finished_at"]


def test_cancel_errors(client):
    job_id = client.post("/v1/jobs/sleep", json={"seconds": 0.2}).json()["id"]
    wait_for(client, job_id, lambda j: j["status"] in FINAL)
    assert client.post(f"/v1/jobs/{job_id}/cancel").status_code == 409
    assert client.post("/v1/jobs/00000000-0000-4000-8000-000000000000/cancel").status_code == 404
    assert client.post("/v1/jobs/sleep", json={"seconds": 0}).status_code == 422
    assert client.post("/v1/jobs/sleep", json={"seconds": 9999}).status_code == 422


def test_orphan_jobs_fail_after_restart(monkeypatch):
    monkeypatch.setenv("VOICELAB_SESSION_TOKEN", TOKEN)
    headers = {"X-VoiceLab-Token": TOKEN}
    with TestClient(app, headers=headers):
        pass  # crea la base

    engine = create_db_engine(load_settings())
    with sessionmaker(engine)() as session:
        running = Job(type="sleep", status=RunStatus.RUNNING, progress=40.0, started_at=datetime.now(UTC))
        queued = Job(type="sleep", status=RunStatus.QUEUED)
        done = Job(type="sleep", status=RunStatus.SUCCEEDED, progress=100.0)
        session.add_all([running, queued, done])
        session.commit()
        ids = running.id, queued.id, done.id
    engine.dispose()

    with TestClient(app, headers=headers) as client:
        orphan_running, orphan_queued, finished = (client.get(f"/v1/jobs/{i}").json() for i in ids)

    assert orphan_running["status"] == "failed"
    assert orphan_running["error_code"] == "interrupted"
    assert "se cerró" in orphan_running["error_message"]
    assert orphan_queued["status"] == "failed" and orphan_queued["error_code"] == "not_started"
    assert finished["status"] == "succeeded"


def _alive(pid):
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32")
    handle = kernel32.OpenProcess(0x1000 | 0x00100000, False, pid)  # QUERY_LIMITED | SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT = sigue vivo
    finally:
        kernel32.CloseHandle(handle)


@pytest.mark.skipif(sys.platform != "win32", reason="Job Objects solo en Windows")
@pytest.mark.parametrize("action", ["close", "terminate"])
def test_process_group_kills_the_whole_tree(action):
    from app.jobs.process_group import ProcessGroup

    code = (
        "import subprocess, sys, time;"
        "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        "print(g.pid, flush=True); time.sleep(60)"
    )
    group = ProcessGroup()
    assert group.protects_tree
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    group.add(child)
    grandchild_pid = int(child.stdout.readline())
    assert _alive(child.pid) and _alive(grandchild_pid)

    getattr(group, action)()
    child.wait(timeout=10)
    deadline = time.monotonic() + 5
    while _alive(grandchild_pid) and time.monotonic() < deadline:
        time.sleep(0.05)

    assert not _alive(grandchild_pid), "el nieto también muere"
    group.close()
