"""User identity and session lifecycle tests with an isolated in-memory DB."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID

import bcrypt
import jwt
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.common import deps, permission_guard, utils
from app.modules.auth import router as auth
from app.modules.users import router as users

@pytest.fixture
def user_db(monkeypatch):
    password = bcrypt.hashpw(b"unit-password", bcrypt.gensalt(rounds=4)).decode()
    fake = SimpleNamespace(
        users=[{"id": "1", "username": "operator", "role": "admin", "status": "active", "password": password},
               {"id": "2", "username": "target", "role": "viewer", "status": "active", "password": password}],
        roles=[{"name": "viewer", "permissions": ["user:read"]}],
        permissions=[{"code": "user:read"}, {"code": "user:write"}],
        auth_session_versions={}, refresh_tokens={}, login_logs=[], operation_logs=[],
    )
    for module in (deps, utils, auth, users):
        monkeypatch.setattr(module, "db", fake)
    return fake


@pytest.fixture
def client(user_db):
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(users.router, prefix="/api/users")

    @app.exception_handler(deps.AuthError)
    async def auth_error(request, exc):
        return JSONResponse(utils.fail(exc.message, exc.code), status_code=exc.code)

    @app.middleware("http")
    async def permissions(request, call_next):
        denied = permission_guard.check_permission(request.method, request.url.path, request.headers.get("Authorization"))
        if denied:
            return JSONResponse(utils.fail(denied, 403), status_code=403)
        return await call_next(request)

    with TestClient(app) as test_client:
        yield test_client


def tokens(client, username):
    response = client.post("/api/auth/login", json={"username": username, "password": "unit-password"}).json()
    assert response["success"]
    return response["data"]


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def assert_revoked(client, token_pair):
    assert utils.verify_token(token_pair["token"]) is None
    assert client.get("/api/auth/user-info", headers=headers(token_pair["token"])).status_code == 401
    assert client.post("/api/auth/refresh", json={"refreshToken": token_pair["refreshToken"]}).json()["code"] == 401

def test_delete_then_create_never_reuses_identity_or_revives_tokens(client, user_db):
    operator, target = tokens(client, "operator"), tokens(client, "target")
    now = datetime.now(timezone.utc)
    legacy = jwt.encode({"userId": "2", "username": "target", "role": "admin",
                         "iat": now, "exp": now + timedelta(hours=1)},
                        utils.JWT_SECRET, algorithm=utils.JWT_ALGORITHM)
    assert client.delete("/api/users/2", headers=headers(operator["token"])).json()["success"]
    assert user_db.auth_session_versions["2"] == 1
    assert target["refreshToken"] not in user_db.refresh_tokens
    response = client.post("/api/users", headers=headers(operator["token"]), json={
        "username": "target", "nickname": "New admin", "email": "new@example.com", "phone": "123",
        "role": "admin", "status": "active", "id": "2", "password": "injected",
    }).json()
    assert response["success"]
    new_id = response["data"]["id"]
    assert str(UUID(new_id)) == new_id
    assert new_id not in {"1", "2"}
    assert "password" not in response["data"]
    assert_revoked(client, target)
    assert utils.verify_token(legacy) is None
    assert utils.verify_token(operator["token"]) is not None
    replacement = next(user for user in user_db.users if user["id"] == new_id)
    assert bcrypt.checkpw(b"123456", replacement["password"].encode())


def test_update_whitelist_preserves_id_password_and_server_fields(client, user_db):
    operator, target = tokens(client, "operator"), tokens(client, "target")
    record = user_db.users[1]
    original_password = record["password"]
    response = client.put("/api/users/2", headers=headers(operator["token"]), json={
        "id": "1", "password": "injected", "createdAt": "fake", "permissions": ["user:write"],
        "sessionVersion": 99, "nickname": "Edited", "email": "edited@example.com", "phone": "123",
        "username": "target", "role": "viewer", "status": "active", "departmentId": "7", "avatar": "avatar.png",
    }).json()
    assert response["success"]
    record = next(user for user in user_db.users if user["id"] == "2")
    assert record["password"] == original_password
    assert record["nickname"] == "Edited"
    assert record["departmentId"] == "7"
    assert not {"permissions", "sessionVersion", "createdAt"}.intersection(record)
    assert response["data"]["id"] == "2"
    assert "password" not in response["data"]
    assert utils.verify_token(target["token"]) is not None


def test_deleted_record_and_session_version_share_db_rollback_boundary(client, user_db):
    operator, target = tokens(client, "operator"), tokens(client, "target")
    snapshot = deepcopy(user_db.__dict__)
    assert client.delete("/api/users/2", headers=headers(operator["token"])).json()["success"]
    assert utils.verify_token(target["token"]) is None
    user_db.__dict__.clear()
    user_db.__dict__.update(snapshot)
    assert deps.auth_required(f"Bearer {target['token']}")["userId"] == "2"
    assert utils.refresh_token_is_valid(user_db.refresh_tokens[target["refreshToken"]])
    assert any(record["id"] == "2" for record in user_db.users)


def test_username_conflict_update_rejected_without_mutation(client, user_db):
    operator = tokens(client, "operator")
    response = client.put("/api/users/2", headers=headers(operator["token"]), json={"username": "operator"}).json()
    assert response["code"] == 400
    assert user_db.users[1]["username"] == "target"
    assert user_db.auth_session_versions == {}

@pytest.mark.parametrize("status", ["inactive", "locked"])
def test_disabling_then_reactivating_never_revives_old_tokens(client, user_db, status):
    operator, target = tokens(client, "operator"), tokens(client, "target")
    assert client.put("/api/users/2", headers=headers(operator["token"]), json={"status": status}).json()["success"]
    assert user_db.auth_session_versions["2"] == 1
    assert client.put("/api/users/2", headers=headers(operator["token"]), json={"status": "active"}).json()["success"]
    assert_revoked(client, target)
    fresh = tokens(client, "target")
    assert utils.verify_token(fresh["token"])["sessionVersion"] == 1
    assert utils.verify_token(operator["token"]) is not None


def test_role_change_revokes_previous_tokens(client, user_db):
    operator, target = tokens(client, "operator"), tokens(client, "target")
    assert client.put("/api/users/2", headers=headers(operator["token"]), json={"role": "admin"}).json()["success"]
    assert_revoked(client, target)
    fresh = tokens(client, "target")
    assert utils.verify_token(fresh["token"])["role"] == "admin"


def test_password_reset_is_explicit_authorized_and_revokes_tokens(client, user_db):
    operator, target = tokens(client, "operator"), tokens(client, "target")
    original_password = user_db.users[1]["password"]
    denied = client.put("/api/users/2/password", headers=headers(target["token"]), json={"password": "new-password"})
    assert denied.status_code == 403
    assert user_db.users[1]["password"] == original_password
    response = client.put("/api/users/2/password", headers=headers(operator["token"]), json={"password": "new-password"}).json()
    assert response["success"] and response["data"] is None
    assert user_db.auth_session_versions["2"] == 1
    assert_revoked(client, target)
    assert bcrypt.checkpw(b"new-password", user_db.users[1]["password"].encode())
    old_login = client.post("/api/auth/login", json={"username": "target", "password": "unit-password"}).json()
    assert old_login["code"] == 401
    new_login = client.post("/api/auth/login", json={"username": "target", "password": "new-password"}).json()
    assert new_login["success"]
    assert utils.verify_token(new_login["data"]["token"])["sessionVersion"] == 1
    assert "new-password" not in str(user_db.operation_logs)


def test_password_route_enforces_authorization_without_middleware(user_db):
    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))
    result = users.change_password("2", request, users.PasswordPayload(password="new-password"),
                                   {"username": "target", "role": "viewer", "userId": "2"})
    assert result["code"] == 403
    assert user_db.auth_session_versions == {}
    assert bcrypt.checkpw(b"unit-password", user_db.users[1]["password"].encode())


@pytest.mark.parametrize("password", [None, {}, 123, "", "x" * 73, "密" * 25])
def test_invalid_password_reset_is_422_without_mutation(client, user_db, password):
    operator = tokens(client, "operator")
    original_password = user_db.users[1]["password"]
    response = client.put("/api/users/2/password", headers=headers(operator["token"]), json={"password": password})
    assert response.status_code == 422
    assert user_db.users[1]["password"] == original_password
    assert user_db.auth_session_versions == {}
