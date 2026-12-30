"""Isolated authentication tests: fake DB and a router-only FastAPI app."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import bcrypt
import jwt
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.common import deps, permission_guard, utils
from app.modules.auth import router as auth

@pytest.fixture
def auth_db(monkeypatch):
    password = bcrypt.hashpw(b"unit-password", bcrypt.gensalt(rounds=4)).decode()
    fake = SimpleNamespace(
        users=[{"id": "1", "username": "admin", "role": "admin", "status": "active", "password": password},
               {"id": "2", "username": "viewer", "role": "viewer", "status": "active", "password": password}],
        roles=[{"name": "viewer", "permissions": ["order:read"]}],
        permissions=[{"code": "order:read"}],
        refresh_tokens={}, auth_session_versions={}, login_logs=[], operation_logs=[],
    )
    for module in (deps, utils, auth):
        monkeypatch.setattr(module, "db", fake)
    return fake


@pytest.fixture
def client(auth_db):
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/auth")

    @app.exception_handler(deps.AuthError)
    async def auth_error(request, exc):
        return JSONResponse(utils.fail(exc.message, exc.code), status_code=exc.code)

    with TestClient(app) as test_client:
        yield test_client


def login(client, username="admin"):
    result = client.post("/api/auth/login", json={"username": username, "password": "unit-password"})
    assert result.json()["success"] is True
    return result.json()["data"]


def legacy_token(user, **extra):
    now = datetime.now(timezone.utc)
    return jwt.encode({"userId": user["id"], "username": user["username"], "role": user["role"],
                       "iat": now, "exp": now + timedelta(hours=1), **extra},
                      utils.JWT_SECRET, algorithm=utils.JWT_ALGORITHM)

@pytest.mark.parametrize("secret", ["", "secret", "nexus-admin-secret-key-2026", "x" * 31])
def test_production_rejects_missing_default_or_short_secret(monkeypatch, secret):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(utils, "JWT_SECRET", secret)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        utils.validate_auth_config()
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        utils.generate_token({"id": "1", "username": "admin", "role": "admin"})


def test_environment_defaults_to_production(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.setattr(utils, "JWT_SECRET", "")
    with pytest.raises(RuntimeError):
        utils.validate_auth_config()


def test_explicit_development_uses_random_fallback(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(utils, "JWT_SECRET", "")
    utils.validate_auth_config()
    token = utils.generate_token({"id": "1", "username": "dev", "role": "viewer"})
    assert utils.verify_token(token)["username"] == "dev"


@pytest.mark.parametrize("setting", ["JWT_EXPIRES_IN_SECONDS", "REFRESH_EXPIRES_IN_SECONDS", "LOG_RETENTION_LIMIT"])
def test_invalid_lifetime_or_retention_is_configuration_error(monkeypatch, setting):
    monkeypatch.setattr(utils, setting, 0)
    with pytest.raises(RuntimeError):
        utils.validate_auth_config()


@pytest.mark.parametrize("claim", ["exp", "iat", "userId", "username", "role"])
def test_jwt_requires_original_claims(auth_db, claim):
    payload = jwt.decode(legacy_token(auth_db.users[0]), utils.JWT_SECRET, algorithms=[utils.JWT_ALGORITHM])
    del payload[claim]
    assert utils.verify_token(jwt.encode(payload, utils.JWT_SECRET, algorithm=utils.JWT_ALGORITHM)) is None


@pytest.mark.parametrize("claim,value", [("iat", None), ("exp", None), ("exp", []), ("userId", {})])
def test_malformed_signed_claims_fail_cleanly(auth_db, claim, value):
    assert utils.verify_token(legacy_token(auth_db.users[0], **{claim: value})) is None


@pytest.mark.parametrize("version", [None, True, "0", -1])
def test_invalid_session_version_rejected(auth_db, version):
    assert utils.verify_token(legacy_token(auth_db.users[0], sessionVersion=version)) is None

@pytest.mark.parametrize("payload", [None, {}, {"username": [], "password": "x"},
    {"username": "admin", "password": {}}, {"username": "admin", "password": 1},
    {"username": " ", "password": "x"}, {"username": "x" * 129, "password": "x"},
    {"username": "admin", "password": "x" * 73}, {"username": "admin", "password": "密" * 25}])
def test_login_rejects_malformed_input(client, payload):
    assert client.post("/api/auth/login", json=payload).status_code == 422


@pytest.mark.parametrize("payload", [None, {}, {"refreshToken": []}, {"refreshToken": {}},
                                     {"refreshToken": 1}, {"refreshToken": ""}, {"refreshToken": "x" * 257}])
def test_refresh_rejects_malformed_input(client, payload):
    assert client.post("/api/auth/refresh", json=payload).status_code == 422


@pytest.mark.parametrize("status", ["inactive", "locked", None])
def test_login_and_existing_access_reject_inactive_account(client, auth_db, status):
    token = login(client)["token"]
    auth_db.users[0]["status"] = status
    assert client.get("/api/auth/user-info", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert client.post("/api/auth/login", json={"username": "admin", "password": "unit-password"}).json()["code"] == 403
    assert permission_guard.check_permission("POST", "/api/orders", f"Bearer {token}") is not None


def test_deleted_admin_never_uses_jwt_role_fallback(client, auth_db):
    token = login(client)["token"]
    auth_db.users.pop(0)
    assert client.get("/api/auth/user-info", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert permission_guard.check_permission("POST", "/api/orders", f"Bearer {token}") is not None


def test_current_role_overrides_admin_claim(client, auth_db):
    token = login(client)["token"]
    auth_db.users[0]["role"] = "viewer"
    assert deps.auth_required(f"Bearer {token}")["role"] == "viewer"
    assert permission_guard.check_permission("POST", "/api/orders", f"Bearer {token}") is not None
    assert permission_guard.check_permission("GET", "/api/orders", f"Bearer {token}") is None


def test_login_wrong_password_and_corrupt_hash_fail_cleanly(client, auth_db):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).json()["code"] == 401
    auth_db.users[0]["password"] = "not-a-bcrypt-hash"
    assert client.post("/api/auth/login", json={"username": "admin", "password": "unit-password"}).json()["code"] == 401

def test_refresh_rotates_and_cannot_replay(client, auth_db):
    tokens = login(client)
    stored = auth_db.refresh_tokens[tokens["refreshToken"]]
    assert (stored["expiresAt"] - stored["createdAt"]).total_seconds() == utils.REFRESH_EXPIRES_IN_SECONDS
    result = client.post("/api/auth/refresh", json={"refreshToken": tokens["refreshToken"]}).json()
    assert result["success"] is True
    assert result["data"]["refreshToken"] != tokens["refreshToken"]
    assert utils.verify_token(result["data"]["token"])["userId"] == "1"
    assert client.post("/api/auth/refresh", json={"refreshToken": tokens["refreshToken"]}).json()["code"] == 401


@pytest.mark.parametrize("legacy", [False, True])
def test_expired_refresh_record_rejected(client, auth_db, legacy):
    token = login(client)["refreshToken"]
    stored = auth_db.refresh_tokens[token]
    stored["createdAt"] = datetime.now(timezone.utc) - timedelta(seconds=utils.REFRESH_EXPIRES_IN_SECONDS + 1)
    if legacy:
        stored.pop("expiresAt")
        stored.pop("sessionVersion")
        stored["createdAt"] = datetime.now() - timedelta(days=8)
    assert client.post("/api/auth/refresh", json={"refreshToken": token}).json()["code"] == 401
    assert token not in auth_db.refresh_tokens


def test_legacy_refresh_record_valid_within_original_lifetime(client, auth_db):
    auth_db.refresh_tokens["legacy"] = {"userId": "1", "username": "admin", "createdAt": datetime.now()}
    assert client.post("/api/auth/refresh", json={"refreshToken": "legacy"}).json()["success"] is True


@pytest.mark.parametrize("created", [None, "2026-12-30", datetime.now(timezone.utc) + timedelta(days=1)])
def test_refresh_missing_invalid_or_future_creation_rejected(client, auth_db, created):
    auth_db.refresh_tokens["bad"] = {"userId": "1", "createdAt": created}
    assert client.post("/api/auth/refresh", json={"refreshToken": "bad"}).json()["code"] == 401


@pytest.mark.parametrize("status,expected", [("inactive", 403), ("locked", 403), ("deleted", 401)])
def test_refresh_rechecks_account(client, auth_db, status, expected):
    token = login(client)["refreshToken"]
    if status == "deleted":
        auth_db.users.pop(0)
    else:
        auth_db.users[0]["status"] = status
    assert client.post("/api/auth/refresh", json={"refreshToken": token}).json()["code"] == expected
    assert token not in auth_db.refresh_tokens


def test_concurrent_refresh_only_one_success(client, auth_db):
    token = login(client)["refreshToken"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: auth.refresh(auth.RefreshPayload(refreshToken=token)), range(2)))
    assert sorted(result["code"] for result in results) == [200, 401]
    assert len(auth_db.refresh_tokens) == 1

def test_logout_revokes_all_user_tokens_including_legacy_but_isolates_other_user(client, auth_db):
    first, second = login(client), login(client)
    other = login(client, "viewer")
    old_access = legacy_token(auth_db.users[0])
    assert deps.auth_required(f"Bearer {old_access}")["userId"] == "1"
    auth_db.refresh_tokens["old-refresh"] = {"userId": "1", "createdAt": datetime.now()}
    response = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {first['token']}"})
    assert response.json()["success"] is True
    for token in (first["token"], second["token"], old_access):
        assert utils.verify_token(token) is None
        assert client.get("/api/auth/user-info", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    for token in (first["refreshToken"], second["refreshToken"], "old-refresh"):
        assert client.post("/api/auth/refresh", json={"refreshToken": token}).json()["code"] == 401
    assert utils.verify_token(other["token"]) is not None
    assert other["refreshToken"] in auth_db.refresh_tokens
    fresh = login(client)
    assert client.get("/api/auth/user-info", headers={"Authorization": f"Bearer {fresh['token']}"}).json()["success"] is True
    assert utils.verify_token(old_access) is None


def test_refresh_session_version_mismatch_rejected(client, auth_db):
    token = login(client)["refreshToken"]
    utils.revoke_user_sessions("1")
    auth_db.refresh_tokens[token] = {"userId": "1", "createdAt": datetime.now()}
    assert client.post("/api/auth/refresh", json={"refreshToken": token}).json()["code"] == 401


def test_session_collection_replacement_and_store_reload_preserve_revocation(auth_db, monkeypatch):
    user = auth_db.users[0]
    old_access = utils.generate_token(user)
    old_legacy = legacy_token(user)
    old_refresh = utils.generate_refresh_token(user)
    refresh_record = deepcopy(auth_db.refresh_tokens[old_refresh])
    utils.revoke_user_sessions(user["id"])
    original_versions = auth_db.auth_session_versions
    auth_db.auth_session_versions = deepcopy(original_versions)
    assert auth_db.auth_session_versions is not original_versions
    assert utils.verify_token(old_access) is None
    assert utils.verify_token(old_legacy) is None
    assert utils.refresh_token_is_valid(refresh_record) is False
    current_access = utils.generate_token(user)
    current_refresh = utils.generate_refresh_token(user)
    assert utils.verify_token(current_access)["sessionVersion"] == 1
    assert auth_db.refresh_tokens[current_refresh]["sessionVersion"] == 1

    # Simulate loading persisted state into a replacement DB after restart.
    restored_db = SimpleNamespace(**deepcopy(auth_db.__dict__))
    monkeypatch.setattr(utils, "db", restored_db)
    assert utils.verify_token(old_access) is None
    assert utils.verify_token(old_legacy) is None
    assert utils.verify_token(current_access)["sessionVersion"] == 1
    utils.revoke_user_sessions(user["id"])
    assert restored_db.auth_session_versions["1"] == 2
    assert auth_db.auth_session_versions["1"] == 1
    assert utils.verify_token(current_access) is None


def test_db_snapshot_rollback_restores_logout_version_and_refresh_records(auth_db):
    user = auth_db.users[0]
    access = utils.generate_token(user)
    legacy_access = legacy_token(user)
    refresh = utils.generate_refresh_token(user)
    before_logout = deepcopy(auth_db.__dict__)
    utils.revoke_user_sessions(user["id"])
    assert auth_db.auth_session_versions["1"] == 1
    assert utils.verify_token(access) is None
    assert refresh not in auth_db.refresh_tokens

    # Match DB deepcopy rollback without a module-level version alias.
    auth_db.__dict__.clear()
    auth_db.__dict__.update(before_logout)
    assert utils.verify_token(access) is not None
    assert utils.verify_token(legacy_access) is not None
    assert utils.refresh_token_is_valid(auth_db.refresh_tokens[refresh]) is True
    utils.revoke_user_sessions(user["id"])
    assert auth_db.auth_session_versions["1"] == 1
    assert utils.verify_token(access) is None


def test_old_fake_db_initializes_session_collection(auth_db):
    del auth_db.auth_session_versions
    token = utils.generate_token(auth_db.users[0])
    assert auth_db.auth_session_versions == {}
    utils.revoke_user_sessions("1")
    assert auth_db.auth_session_versions == {"1": 1}
    assert utils.verify_token(token) is None


def test_operation_log_retention_and_real_request_ip(auth_db, monkeypatch):
    monkeypatch.setattr(utils, "LOG_RETENTION_LIMIT", 2)
    request = SimpleNamespace(client=SimpleNamespace(host="203.0.113.4"))
    utils.add_operation_log("admin", "test", "first")
    utils.add_operation_log("admin", "test", "second", request=request)
    utils.add_operation_log("admin", "test", "third", ip="203.0.113.5")
    assert [log["action"] for log in auth_db.operation_logs] == ["third", "second"]
    assert [log["ip"] for log in auth_db.operation_logs] == ["203.0.113.5", "203.0.113.4"]


def test_login_logout_logs_bounded_and_use_request_ip(client, auth_db, monkeypatch):
    monkeypatch.setattr(utils, "LOG_RETENTION_LIMIT", 2)
    for _ in range(3):
        token = login(client)["token"]
        assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"}).json()["success"] is True
    assert len(auth_db.login_logs) == len(auth_db.operation_logs) == 2
    assert all(log["ip"] == "testclient" for log in auth_db.login_logs + auth_db.operation_logs)
