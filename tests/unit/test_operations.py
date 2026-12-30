import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.common.persistence import db_persistence
from app.main import app
from app.modules.files import router as files_module


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(files_module, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(db_persistence, "enabled", False)
    monkeypatch.setattr(db_persistence, "engine", None)
    instance = TestClient(app)
    yield instance
    instance.close()


def test_health_and_readiness(client, monkeypatch, tmp_path):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.headers["X-Request-ID"]
    assert client.get("/api/health/ready").json()["data"]["checks"] == {"database": "memory", "storage": "writable"}
    engine = create_engine(f"sqlite:///{tmp_path / 'ready.db'}")
    monkeypatch.setattr(db_persistence, "enabled", True)
    monkeypatch.setattr(db_persistence, "engine", engine)
    try:
        assert client.get("/api/health/ready").json()["data"]["checks"]["database"] == "ok"
        def broken():
            raise OSError("storage unavailable")
        monkeypatch.setattr(files_module, "_upload_dir", broken)
        assert client.get("/api/health/ready").status_code == 503
    finally:
        engine.dispose()


def test_production_readiness_requires_database(client, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    response = client.get("/api/health/ready")
    assert response.status_code == 503
    assert response.json()["data"]["checks"]["database"] == "unavailable"


def test_cors_only_allows_configured_origins(client):
    headers = {"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"}
    assert client.options("/api/health", headers=headers).headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    headers["Origin"] = "https://untrusted.vercel.app"
    assert "Access-Control-Allow-Origin" not in client.options("/api/health", headers=headers).headers
