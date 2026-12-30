from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.common.db import db
from app.common.utils import generate_token
from app.main import app
from app.modules.files import router as files_module
from app.modules.resource_analytics.router import analyze_resources


@pytest.fixture
def resources(monkeypatch, tmp_path):
    monkeypatch.setattr(files_module, "UPLOAD_DIR", tmp_path)
    (tmp_path / "ok.txt").write_text("hello")
    files = [
        {"id": "1", "name": "ok.txt", "ext": "txt", "size": 5, "createdAt": "2026-12-30 09:00:00"},
        {"id": "2", "name": "gone.pdf", "ext": "pdf", "size": 10, "createdAt": "2026-12-29 09:00:00"},
        {"id": "3", "name": "old.txt", "ext": "txt", "size": 20, "createdAt": "2026-11-01 09:00:00"},
        {"id": "4", "name": "invalid.txt", "size": "invalid", "createdAt": "invalid"},
    ]
    emails = [
        {"id": "1", "to": "a@example.com", "createdAt": "2026-12-30 10:00:00", "attachmentIds": ["1", "2", "removed"]},
        {"id": "2", "to": "a@example.com", "createdAt": "2026-12-29 10:00:00", "attachmentIds": []},
        {"id": "3", "to": "b@example.com", "createdAt": "bad"},
    ]
    monkeypatch.setattr(db, "files", files)
    monkeypatch.setattr(db, "emails", emails)
    return files, emails


def test_window_and_quality(resources):
    result = analyze_resources(*resources, 7, date(2026, 12, 30))
    assert result["summary"] == {"fileCount": 2, "totalBytes": 15, "emailCount": 2, "recipientCount": 1, "attachmentReferences": 3}
    assert len(result["daily"]) == 7
    assert result["daily"][0] == {"date": "2026-12-24", "fileCount": 0, "totalBytes": 0, "emailCount": 0}
    assert result["daily"][-1]["totalBytes"] == 5
    assert result["quality"] == {"missingFiles": 1, "missingAttachments": 2, "invalidFileDates": 1, "invalidEmailDates": 1}
    assert result["topRecipients"] == [{"name": "a@example.com", "count": 2}]


def test_empty_and_invalid_sizes(tmp_path, monkeypatch):
    monkeypatch.setattr(files_module, "UPLOAD_DIR", tmp_path)
    result = analyze_resources([], [], 30, date(2026, 12, 30))
    assert result["summary"]["fileCount"] == 0
    assert len(result["daily"]) == 30
    assert result["fileTypes"] == []
    invalid = [{"id": "1", "name": "../bad", "size": -10, "createdAt": "2026-12-30"}]
    result = analyze_resources(invalid, [], 7, date(2026, 12, 30))
    assert result["summary"]["totalBytes"] == 0
    assert result["quality"]["missingFiles"] == 1


def test_endpoint_permissions_and_validation(resources, monkeypatch):
    users = [
        {"id": "1", "username": "admin", "role": "admin", "status": "active"},
        {"id": "2", "username": "files-only", "role": "files-only", "status": "active"},
        {"id": "3", "username": "reader", "role": "reader", "status": "active"},
    ]
    monkeypatch.setattr(db, "users", users)
    monkeypatch.setattr(db, "roles", [
        {"name": "files-only", "permissions": ["file:read"]},
        {"name": "reader", "permissions": ["file:read", "email:read"]},
    ])
    client = TestClient(app)
    assert client.get("/api/resource-analytics").json()["code"] == 401
    token = generate_token(users[1])
    assert client.get("/api/resource-analytics", headers={"Authorization": f"Bearer {token}"}).json()["code"] == 403
    token = generate_token(users[2])
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/resource-analytics?days=14", headers=headers).status_code == 422
    assert client.get("/api/resource-analytics?days=7", headers=headers).json()["data"]["days"] == 7
    assert db.files == resources[0]
