"""Isolated resource API tests: no real lifespan, persistence or authentication."""
from copy import deepcopy
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from app.common.db import db
from app.common.deps import auth_required
from app.common import request_guard
from app.modules.files import router as files
from app.modules.emails import router as emails

@pytest.fixture
def resources(tmp_path, monkeypatch):
    original = deepcopy(db.__dict__)
    db.files, db.emails, db.operation_logs = [], [], []
    db.email_idempotency = {}
    monkeypatch.setattr(files, "UPLOAD_DIR", tmp_path)
    app = FastAPI()
    app.include_router(files.router, prefix="/api/files")
    app.include_router(emails.router, prefix="/api/emails")
    app.state.fail_flush = False
    app.state.flush_count = 0
    app.state.user = {"id": "test-user", "username": "tester"}
    app.dependency_overrides[auth_required] = lambda: app.state.user
    monkeypatch.setattr(request_guard, "check_permission", lambda *args: None)

    class IsolatedPersistence:
        def flush(self):
            if app.state.fail_flush:
                raise OSError("injected persistence failure")
            app.state.flush_count += 1

    # Exercise the actual application guard, replacing only external persistence
    # and auth/permissions. No real application lifespan or database is opened.
    monkeypatch.setattr(request_guard, "db_persistence", IsolatedPersistence())
    app.middleware("http")(request_guard.guard_request)
    app.add_middleware(request_guard.RequestBodyLimitMiddleware)

    try:
        with TestClient(app) as client:
            yield client, tmp_path, app
    finally:
        db.__dict__.clear()
        db.__dict__.update(original)


def upload(client, name="one.txt", content=b"hello"):
    response = client.post("/api/files/upload", files=[("files", (name, content, "text/plain"))])
    assert response.status_code == 200, response.text
    assert response.json()["code"] == 200, response.text
    return response.json()["data"][0]


def mail_payload(**kwargs):
    return {"to": "alice@example.com", "subject": "Subject", "content": "Body", **kwargs}

def test_upload_streaming_sanitization_and_disk_collision(resources, monkeypatch):
    client, directory, _ = resources
    (directory / "one.txt").write_bytes(b"untracked")
    reads = []
    original_read = UploadFile.read

    async def bounded_read(self, size=-1):
        assert size == files.CHUNK_SIZE
        reads.append(size)
        return await original_read(self, size)

    monkeypatch.setattr(UploadFile, "read", bounded_read)
    record = upload(client, "../../one.txt", b"x" * (files.CHUNK_SIZE + 1))
    UUID(record["id"])
    assert record["name"] == "one_1.txt"
    assert record["size"] == files.CHUNK_SIZE + 1
    assert len(reads) >= 3
    assert (directory / "one.txt").read_bytes() == b"untracked"
    assert (directory / record["name"]).is_file()
    assert not list(directory.glob(".resource-*"))


def test_upload_limits_and_atomic_rejection(resources, monkeypatch):
    client, directory, _ = resources
    monkeypatch.setattr(files, "MAX_FILE_SIZE", 3)
    response = client.post("/api/files/upload", files=[
        ("files", ("ok.txt", b"ok")), ("files", ("large.txt", b"large")),
    ])
    assert response.status_code == 413
    assert db.files == [] and list(directory.iterdir()) == []
    response = client.post("/api/files/upload", files=[("files", (f"{i}.txt", b"")) for i in range(21)])
    assert response.status_code == 413
    assert list(directory.iterdir()) == []
    monkeypatch.setattr(files, "MAX_FILE_SIZE", 20 * 1024 * 1024)
    monkeypatch.setattr(files, "MAX_TOTAL_SIZE", 10)
    assert client.post("/api/files/upload", files=[("files", ("a", b"a"))]).status_code == 413


def test_filename_byte_limit_and_suffix_collision(resources):
    client, directory, _ = resources
    response = client.post("/api/files/upload", files=[("files", ("中" * 81, b"a"))])
    assert response.status_code == 400
    name = "中" * 78 + ".txt"
    first, second = upload(client, name), upload(client, name)
    assert first["id"] != second["id"]
    assert len(second["name"].encode()) <= 240
    assert len(list(directory.iterdir())) == 2


def test_missing_file_rename_and_unsafe_legacy_paths(resources):
    client, directory, _ = resources
    record = upload(client)
    (directory / record["name"]).unlink()
    response = client.put(f"/api/files/{record['id']}/rename", json={"name": "new"})
    assert response.status_code == 404
    assert db.files[0]["name"] == "one.txt"
    db.files[0]["name"] = "../outside"
    assert client.get(f"/api/files/{record['id']}/download").status_code == 400
    assert client.delete(f"/api/files/{record['id']}").status_code == 400


def test_symlink_attachment_and_download_rejected(resources):
    client, directory, _ = resources
    outside = directory.parent / "outside-resource.txt"
    outside.write_bytes(b"secret")
    (directory / "linked.txt").symlink_to(outside)
    db.files.append({"id": "legacy", "name": "linked.txt"})
    assert client.get("/api/files/legacy/download").status_code == 400
    response = client.post("/api/emails/send", json=mail_payload(attachmentIds=["legacy"]))
    assert response.json()["code"] == 400
    assert db.emails == []
    assert outside.read_bytes() == b"secret"

@pytest.mark.parametrize("patch", [
    {"to": [f"u{i}@example.com" for i in range(101)]},
    {"to": ";".join(f"u{i}@example.com" for i in range(101))},
    {"attachmentIds": ["x"] * 101}, {"attachmentIds": "x"},
    {"subject": "s" * 201}, {"content": "c" * 10001},
    {"to": 4}, {"subject": 3}, {"to": "invalid"},
])
def test_email_pydantic_limits(resources, patch):
    client, _, _ = resources
    assert client.post("/api/emails/send", json=mail_payload(**patch)).status_code == 422
    assert db.emails == []


@pytest.mark.parametrize("recipients", [
    {"to": "a@example.com;b@example.com"},
    {"to": ["a@example.com", "b@example.com"]},
    {"to": "", "recipients": ["a@example.com", "b@example.com"]},
])
def test_email_compatible_recipients_and_uuid(resources, recipients):
    client, _, _ = resources
    response = client.post("/api/emails/send", json=mail_payload(**recipients))
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["count"] == 2
    for record in data["list"]:
        UUID(record["id"])
        assert record["status"] == "sent"


def test_email_exact_input_boundaries(resources):
    client, directory, _ = resources
    (directory / "shared.txt").write_bytes(b"attachment")
    db.files = [{"id": str(index), "name": "shared.txt", "size": 10} for index in range(100)]
    response = client.post("/api/emails/send", json=mail_payload(
        to=[f"u{index}@example.com" for index in range(100)],
        attachmentIds=list(range(100)), subject="s" * 200, content="c" * 10000,
    ))
    assert response.status_code == 200
    assert response.json()["data"]["count"] == 100
    assert len(db.emails[0]["attachmentIds"]) == 100


def test_attachment_snapshot_and_availability(resources):
    client, directory, _ = resources
    attachment = upload(client)
    response = client.post("/api/emails/send", json=mail_payload(attachmentIds=[attachment["id"]]))
    record = response.json()["data"]["list"][0]
    client.put(f"/api/files/{attachment['id']}/rename", json={"name": "renamed"})
    detail = client.get(f"/api/emails/{record['id']}").json()["data"]
    assert detail["attachmentNames"] == ["one.txt"]
    assert detail["attachments"][0]["name"] == "one.txt"
    assert detail["attachmentAvailability"][0]["status"] == "available"
    (directory / "renamed.txt").unlink()
    detail = client.get(f"/api/emails/{record['id']}").json()["data"]
    assert detail["attachmentAvailability"][0]["status"] == "missing"
    missing = client.post("/api/emails/send", json=mail_payload(attachmentIds=[attachment["id"]]))
    assert missing.json()["code"] == 400
    client.delete(f"/api/files/{attachment['id']}")
    detail = client.get(f"/api/emails/{record['id']}").json()["data"]
    assert detail["attachmentAvailability"][0]["status"] == "deleted"
    assert detail["attachmentNames"] == ["one.txt"]


def test_idempotency_explicit_only_and_user_scoped(resources):
    client, _, app = resources
    payload, headers = mail_payload(), {"Idempotency-Key": "send-once"}
    first = client.post("/api/emails/send", json=payload, headers=headers)
    second = client.post("/api/emails/send", json=payload, headers=headers)
    assert first.json() == second.json() and len(db.emails) == 1
    conflict = client.post("/api/emails/send", json=mail_payload(subject="Other"), headers=headers)
    assert conflict.status_code == 409
    client.post("/api/emails/send", json=payload)
    client.post("/api/emails/send", json=payload)
    assert len(db.emails) == 3
    app.state.user = {"id": "other", "username": "other"}
    client.post("/api/emails/send", json=payload, headers=headers)
    assert len(db.emails) == 4


def test_idempotency_prefers_jwt_user_id_not_reusable_username(resources):
    client, _, app = resources
    headers = {"Idempotency-Key": "shared-key"}
    app.state.user = {"userId": "jwt-first", "id": "ignored-id", "username": "reused-name"}
    first = client.post("/api/emails/send", json=mail_payload(), headers=headers)
    app.state.user = {"userId": "jwt-second", "id": "ignored-id", "username": "reused-name"}
    second = client.post("/api/emails/send", json=mail_payload(), headers=headers)
    assert first.json()["data"]["list"][0]["id"] != second.json()["data"]["list"][0]["id"]
    assert set(db.email_idempotency) == {"jwt-first", "jwt-second"}
    assert len(db.emails) == 2


def test_idempotency_requires_stable_identity(resources):
    client, _, app = resources
    app.state.user = {"username": "reused-name"}
    response = client.post("/api/emails/send", json=mail_payload(), headers={"Idempotency-Key": "key"})
    assert response.status_code == 403
    assert db.emails == [] and db.email_idempotency == {}


def test_resource_operation_logs_use_request_ip(resources):
    client, _, _ = resources
    record = upload(client)
    client.put(f"/api/files/{record['id']}/rename", json={"name": "new"})
    client.post("/api/emails/send", json=mail_payload())
    assert len(db.operation_logs) == 3
    assert all(log["ip"] == "testclient" for log in db.operation_logs)


def test_idempotency_replay_after_attachment_deletion(resources):
    client, _, _ = resources
    record = upload(client)
    payload = mail_payload(attachmentIds=[record["id"]])
    headers = {"Idempotency-Key": "attachment-send"}
    first = client.post("/api/emails/send", json=payload, headers=headers)
    client.delete(f"/api/files/{record['id']}")
    assert client.post("/api/emails/send", json=payload, headers=headers).json() == first.json()
    assert len(db.emails) == 1

def test_chunked_wire_limit_before_multipart_completion(resources, monkeypatch):
    client, directory, _ = resources
    monkeypatch.setattr(files, "MAX_TOTAL_SIZE", 100)
    body = b'--boundary\r\nContent-Disposition: form-data; name="files"; filename="a.txt"\r\n\r\n' + b"x" * 200 + b"\r\n--boundary--\r\n"
    response = client.post("/api/files/upload", content=iter([body[:80], body[80:]]), headers={
        "Content-Type": "multipart/form-data; boundary=boundary",
    })
    assert response.status_code == 413
    assert db.files == [] and list(directory.iterdir()) == []


def test_business_failure_real_guard_does_not_flush(resources):
    client, _, app = resources
    response = client.post("/api/emails/send", json=mail_payload(attachmentIds=["absent"]))
    assert response.status_code == 200 and response.json()["code"] == 400
    assert app.state.flush_count == 0 and db.emails == []
    assert response.headers.get("X-Request-ID")


def test_single_file_actual_twenty_mb_boundary(resources):
    client, directory, _ = resources
    record = upload(client, "boundary.bin", b"x" * files.MAX_FILE_SIZE)
    assert (directory / record["name"]).stat().st_size == 20 * 1024 * 1024
    response = client.post("/api/files/upload", files=[("files", ("large.bin", b"x" * (files.MAX_FILE_SIZE + 1)))])
    assert response.status_code == 413
    assert len(db.files) == 1
    assert {path.name for path in directory.iterdir()} == {"boundary.bin"}


def test_upload_flush_failure_and_retry(resources):
    client, directory, app = resources
    app.state.fail_flush = True
    assert client.post("/api/files/upload", files=[("files", ("a.txt", b"a"))]).status_code == 503
    assert db.files == [] and list(directory.iterdir()) == []
    app.state.fail_flush = False
    assert upload(client, "a.txt")["name"] == "a.txt"


def test_rename_delete_flush_failure_and_commit_cleanup(resources):
    client, directory, app = resources
    record = upload(client)
    app.state.fail_flush = True
    response = client.put(f"/api/files/{record['id']}/rename", json={"name": "renamed"})
    assert response.status_code == 503
    assert (directory / "one.txt").read_bytes() == b"hello"
    assert not (directory / "renamed.txt").exists()
    assert db.files[0]["name"] == "one.txt"
    assert client.delete(f"/api/files/{record['id']}").status_code == 503
    assert (directory / "one.txt").is_file() and len(db.files) == 1
    assert not list(directory.glob(".resource-*"))
    app.state.fail_flush = False
    assert client.delete(f"/api/files/{record['id']}").json()["code"] == 200
    assert list(directory.iterdir()) == [] and db.files == []


def test_batch_rename_midway_failure_restores_disk_metadata(resources, monkeypatch):
    client, directory, _ = resources
    first, second = upload(client, "first.txt"), upload(client, "second.txt")
    original_move = files.move_no_replace
    calls = 0

    def fail_second(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("injected disk failure")
        original_move(source, destination)

    monkeypatch.setattr(files, "move_no_replace", fail_second)
    response = client.post("/api/files/batch-rename", json={
        "ids": [first["id"], second["id"]], "mode": "prefix", "prefix": "new",
    })
    assert response.status_code == 503
    assert {path.name for path in directory.iterdir()} == {"first.txt", "second.txt"}
    assert {record["name"] for record in db.files} == {"first.txt", "second.txt"}


def test_delete_local_log_failure_is_reversible(resources, monkeypatch):
    client, directory, _ = resources
    record = upload(client)

    def unavailable(*args, **kwargs):
        raise OSError("injected log failure")

    monkeypatch.setattr(files, "add_operation_log", unavailable)
    assert client.delete(f"/api/files/{record['id']}").status_code == 503
    assert (directory / "one.txt").is_file() and len(db.files) == 1
    assert not list(directory.glob(".resource-*"))


def test_mail_flush_failure_does_not_consume_idempotency_key(resources):
    client, _, app = resources
    app.state.fail_flush = True
    headers = {"Idempotency-Key": "retry-after-failure"}
    assert client.post("/api/emails/send", json=mail_payload(), headers=headers).status_code == 503
    assert db.emails == [] and db.email_idempotency == {}
    app.state.fail_flush = False
    assert client.post("/api/emails/send", json=mail_payload(), headers=headers).json()["data"]["count"] == 1
    assert len(db.emails) == 1
