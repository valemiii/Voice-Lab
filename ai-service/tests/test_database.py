import sqlite3

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import TOKEN

EXPECTED_TABLES = {
    "projects",
    "datasets",
    "dataset_files",
    "training_runs",
    "voice_models",
    "jobs",
    "conversions",
    "experiments",
    "tts_syntheses",
    "audio_assets",
    "app_settings",
    "alembic_version",
}


def test_migration_creates_database_and_storage_folders(client, isolated_data_dir):
    db_path = isolated_data_dir / "db" / "voicelab.db"
    assert db_path.is_file()
    with sqlite3.connect(db_path) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    assert EXPECTED_TABLES <= tables
    assert version == "0008"
    for folder in ("datasets", "experiments", "models", "inputs", "outputs", "temp", "logs", "db"):
        assert (isolated_data_dir / folder).is_dir()


def test_v1_routes_require_the_session_token(client):
    response = client.get("/v1/projects", headers={"X-VoiceLab-Token": "otro"})
    assert response.status_code == 401


def test_project_crud(client):
    created = client.post("/v1/projects", json={"name": "  Mi voz  ", "description": "Grabaciones de prueba"})
    assert created.status_code == 201
    project = created.json()
    assert project["name"] == "Mi voz"

    assert client.get(f"/v1/projects/{project['id']}").json()["description"] == "Grabaciones de prueba"
    assert [p["id"] for p in client.get("/v1/projects").json()] == [project["id"]]

    assert client.delete(f"/v1/projects/{project['id']}").status_code == 204
    assert client.get(f"/v1/projects/{project['id']}").status_code == 404


def test_dataset_crud_and_project_filter(client):
    project_a = client.post("/v1/projects", json={"name": "A"}).json()
    project_b = client.post("/v1/projects", json={"name": "B"}).json()
    dataset = client.post("/v1/datasets", json={"project_id": project_a["id"], "name": "Sesión 1"})
    assert dataset.status_code == 201
    assert dataset.json()["status"] == "draft"
    assert dataset.json()["total_duration_seconds"] == 0
    client.post("/v1/datasets", json={"project_id": project_b["id"], "name": "Otra"})

    filtered = client.get("/v1/datasets", params={"project_id": project_a["id"]}).json()
    assert [d["name"] for d in filtered] == ["Sesión 1"]
    assert len(client.get("/v1/datasets").json()) == 2

    dataset_id = dataset.json()["id"]
    assert client.get(f"/v1/datasets/{dataset_id}").json()["project_id"] == project_a["id"]
    assert client.delete(f"/v1/datasets/{dataset_id}").status_code == 204
    assert client.get(f"/v1/datasets/{dataset_id}").status_code == 404


def test_project_with_datasets_cannot_be_deleted(client):
    project = client.post("/v1/projects", json={"name": "Con datos"}).json()
    client.post("/v1/datasets", json={"project_id": project["id"], "name": "D"})

    response = client.delete(f"/v1/projects/{project['id']}")
    assert response.status_code == 409
    assert "datasets" in response.json()["detail"]


def test_dataset_for_unknown_project_is_404(client):
    response = client.post(
        "/v1/datasets", json={"project_id": "00000000-0000-4000-8000-000000000000", "name": "X"}
    )
    assert response.status_code == 404


def test_invalid_data_returns_clear_422(client):
    empty_name = client.post("/v1/projects", json={"name": "   "})
    assert empty_name.status_code == 422
    assert empty_name.json() == {
        "detail": "Datos inválidos",
        "errors": [{"field": "name", "message": "No puede estar vacío"}],
    }

    missing = client.post("/v1/projects", json={})
    assert missing.json()["errors"] == [{"field": "name", "message": "Campo obligatorio"}]

    bad_id = client.get("/v1/projects/no-es-un-uuid")
    assert bad_id.status_code == 422
    assert bad_id.json()["errors"][0]["message"] == "Identificador inválido"

    extra = client.post("/v1/projects", json={"name": "Ok", "admin": True})
    assert extra.status_code == 422
    assert extra.json()["errors"] == [{"field": "admin", "message": "Campo no permitido"}]


def test_data_survives_a_service_restart(monkeypatch):
    monkeypatch.setenv("VOICELAB_SESSION_TOKEN", TOKEN)
    headers = {"X-VoiceLab-Token": TOKEN}
    with TestClient(app, headers=headers) as first_run:
        project_id = first_run.post("/v1/projects", json={"name": "Persistente"}).json()["id"]

    with TestClient(app, headers=headers) as second_run:
        response = second_run.get(f"/v1/projects/{project_id}")

    assert response.status_code == 200
    assert response.json()["name"] == "Persistente"
