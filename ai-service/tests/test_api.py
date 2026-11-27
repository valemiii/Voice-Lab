from fastapi.testclient import TestClient

from app.main import app


def test_health_is_available_without_session_token():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["service"] == "voice-lab-ai"
    assert response.json()["status"] == "ok"


def test_diagnostics_requires_the_session_token(monkeypatch):
    monkeypatch.setenv("VOICELAB_SESSION_TOKEN", "test-session-token")
    with TestClient(app) as client:
        unauthorized = client.get("/diagnostics")
        authorized = client.get("/diagnostics", headers={"X-VoiceLab-Token": "test-session-token"})

    assert unauthorized.status_code == 401
    assert authorized.status_code == 200
    assert "python_version" in authorized.json()
    assert "ffmpeg" in authorized.json()
