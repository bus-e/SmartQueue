from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_health_shows_deploy_markers(monkeypatch):
    """Маркеры развёртывания: какой коммит работает и когда запущен сервер — по ним считается TTM."""
    from datetime import datetime

    from app.main import create_app

    monkeypatch.setenv("GIT_COMMIT", "a1b2c3d")
    body = TestClient(create_app()).get("/api/v1/health").json()
    assert body["commit"] == "a1b2c3d"
    assert datetime.fromisoformat(body["started_at"]).tzinfo is not None


def test_openapi_is_published():
    assert client.get("/api/v1/openapi.json").status_code == 200


def test_code_check():
    assert client.get("/api/v1/codes/k7m 2qx/check").json() == {"code": "K7M2QX", "valid": True}
    assert client.get("/api/v1/codes/K0M2QX/check").json()["valid"] is False
