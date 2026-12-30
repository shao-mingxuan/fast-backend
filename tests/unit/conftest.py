"""Unit tests use a public test-only signing key, never deployment credentials."""

import pytest

from app.common import utils


@pytest.fixture(autouse=True)
def isolated_auth_config(monkeypatch):
    monkeypatch.setattr(utils, "JWT_SECRET", "unit-test-signing-key-not-for-production-0123456789")
    monkeypatch.setattr(utils.db, "auth_session_versions", {})
    monkeypatch.setenv("APP_ENV", "test")
