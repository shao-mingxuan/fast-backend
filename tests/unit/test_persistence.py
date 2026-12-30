import asyncio

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

from app.common.db import db
from app.common import persistence
from app.common.persistence import PersistenceManager, app_state, metadata
from app.common.request_guard import RequestBodyLimitMiddleware, guard_request
from app.common.utils import fail, success


@pytest.fixture
def isolated_db(monkeypatch):
    monkeypatch.setattr(db, "files", [])
    monkeypatch.setattr(db, "emails", [])
    return db


@pytest.fixture
def manager(tmp_path, isolated_db):
    instance = PersistenceManager()
    instance.engine = create_engine(f"sqlite:///{tmp_path / 'state.db'}")
    instance.enabled = True
    metadata.create_all(instance.engine)
    yield instance
    instance.engine.dispose()


def test_flush_failure_preserves_hashes_and_database(manager, monkeypatch):
    manager.flush(force=True)
    hashes = manager._hashes.copy()
    db.files.append({"id": "new", "name": "new.txt"})
    db.emails.append({"id": "new"})
    original = manager._upsert

    def fail_second(connection, name, payload):
        if name == "emails":
            raise RuntimeError("write failed")
        return original(connection, name, payload)

    monkeypatch.setattr(manager, "_upsert", fail_second)
    with pytest.raises(RuntimeError, match="write failed"):
        manager.flush()
    assert manager._hashes == hashes
    with manager.engine.connect() as connection:
        assert connection.execute(select(app_state.c.payload).where(app_state.c.collection == "files")).scalar_one() == []
    monkeypatch.setattr(manager, "_upsert", original)
    assert manager.flush() == 2


def test_restart_loads_committed_state(manager, monkeypatch):
    db.files.append({"id": "saved", "name": "saved.txt"})
    monkeypatch.setattr(db, "auth_session_versions", {"1": 2})
    monkeypatch.setattr(db, "email_idempotency", {"1": {"request-key": {"fingerprint": "saved"}}})
    manager.flush(force=True)
    monkeypatch.setattr(db, "files", [])
    monkeypatch.setattr(db, "auth_session_versions", {})
    monkeypatch.setattr(db, "email_idempotency", {})
    other = PersistenceManager()
    other.engine = manager.engine
    other._sync_with_database()
    assert db.files == [{"id": "saved", "name": "saved.txt"}]
    assert db.auth_session_versions == {"1": 2}
    assert db.email_idempotency == {"1": {"request-key": {"fingerprint": "saved"}}}


@pytest.fixture
def guarded_client(monkeypatch, isolated_db):
    application = FastAPI()
    application.middleware("http")(guard_request)
    monkeypatch.setattr("app.common.request_guard.check_permission", lambda *args: None)
    monkeypatch.setattr(persistence.db_persistence, "flush", lambda: 0)

    @application.post("/api/change")
    def change(request: Request):
        db.files.append({"id": "new"})
        return success({"saved": True})

    @application.post("/api/reject")
    def reject(request: Request):
        db.files.append({"id": "rejected"})
        return fail("rejected")

    @application.post("/api/crash")
    def crash(request: Request):
        db.files.append({"id": "crashed"})
        raise RuntimeError("sensitive internal error")

    with TestClient(application) as client:
        yield client


def test_failed_commit_returns_503_and_restores_memory(guarded_client, monkeypatch):
    def crash():
        raise RuntimeError("database credential must not be exposed")

    monkeypatch.setattr(persistence.db_persistence, "flush", crash)
    response = guarded_client.post("/api/change")
    assert response.status_code == 503
    assert response.json()["code"] == 503
    assert "credential" not in response.text
    assert db.files == []
    assert response.headers["X-Request-ID"]


def test_business_failure_and_exception_restore_memory(guarded_client):
    assert guarded_client.post("/api/reject").json()["code"] == 400
    assert db.files == []
    response = guarded_client.post("/api/crash")
    assert response.status_code == 500
    assert "sensitive" not in response.text
    assert db.files == []


def test_success_commits_memory(guarded_client):
    assert guarded_client.post("/api/change").json()["code"] == 200
    assert db.files == [{"id": "new"}]


def test_backup_restore_and_overwrite_protection(manager, tmp_path):
    from scripts.backup_db import backup, restore

    manager.flush(force=True)
    path = tmp_path / "backup.json"
    backup(manager.engine, path)
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        backup(manager.engine, path)
    with pytest.raises(ValueError, match="confirm-restore"):
        restore(manager.engine, path)
    db.files.append({"id": "later"})
    manager.flush()
    restore(manager.engine, path, confirmed=True)
    with manager.engine.connect() as connection:
        assert connection.execute(select(app_state.c.payload).where(app_state.c.collection == "files")).scalar_one() == []
    path.write_text(path.read_text().replace('"version": 1', '"version": 2'))
    with pytest.raises(ValueError, match="校验和"):
        restore(manager.engine, path, confirmed=True)


def test_slow_body_does_not_hold_data_lock_and_times_out(monkeypatch):
    application = FastAPI()
    application.middleware("http")(guard_request)
    application.add_middleware(RequestBodyLimitMiddleware, receive_timeout=0.2)
    monkeypatch.setattr("app.common.request_guard.check_permission", lambda *args: None)
    monkeypatch.setattr(persistence.db_persistence, "flush", lambda: 0)

    @application.post("/api/change")
    async def change(request: Request):
        await request.body()
        return success()

    @application.get("/api/read")
    def read():
        return success()

    async def exercise():
        entered = asyncio.Event()
        never_complete = asyncio.Event()

        async def slow_body():
            yield b"partial"
            entered.set()
            await never_complete.wait()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://test") as client:
            posting = asyncio.create_task(client.post("/api/change", content=slow_body()))
            await asyncio.wait_for(entered.wait(), 1)
            assert (await asyncio.wait_for(client.get("/api/read"), 0.1)).status_code == 200
            assert (await asyncio.wait_for(posting, 1)).status_code == 408

    asyncio.run(exercise())
