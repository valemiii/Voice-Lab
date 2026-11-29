import pytest
from fastapi.testclient import TestClient

from app.main import app

TOKEN = "test-session-token"


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """Cada prueba usa su propia carpeta de datos; nunca storage-dev ni %APPDATA%."""
    data_dir = tmp_path / "storage"
    monkeypatch.setenv("VOICELAB_DATA_DIR", str(data_dir))
    return data_dir


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("VOICELAB_SESSION_TOKEN", TOKEN)
    with TestClient(app, headers={"X-VoiceLab-Token": TOKEN}) as test_client:
        yield test_client
