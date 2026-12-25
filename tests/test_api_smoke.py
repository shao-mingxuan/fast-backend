"""
后端 API 冒烟测试

针对本地服务（默认 http://localhost:3001）执行：
    .venv/bin/pytest tests

针对已部署服务执行：
    SMOKE_BASE_URL=https://fast-backend-qy21.onrender.com .venv/bin/pytest tests

可选环境变量：SMOKE_BASE_URL、SMOKE_USERNAME（默认 admin）、SMOKE_PASSWORD（默认 admin）
"""

import os

import httpx
import pytest

BASE_URL = os.getenv("SMOKE_BASE_URL", "http://localhost:3001").rstrip("/")
USERNAME = os.getenv("SMOKE_USERNAME", "admin")
PASSWORD = os.getenv("SMOKE_PASSWORD", "admin")


@pytest.fixture(scope="module")
def client():
    # Render 免费实例冷启动较慢，超时时间放宽
    with httpx.Client(base_url=f"{BASE_URL}/api", timeout=60.0) as client:
        yield client


def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["code"] == 200
    assert body["data"]["status"] == "ok"


def test_login_returns_token_and_user_info(client):
    res = client.post("/auth/login", json={"username": USERNAME, "password": PASSWORD})
    assert res.status_code == 200
    body = res.json()
    assert body["code"] == 200
    assert body["data"]["token"]
    assert body["data"]["userInfo"]["username"] == USERNAME
    assert "password" not in body["data"]["userInfo"]


def test_protected_endpoint_requires_login(client):
    res = client.get("/users")
    assert res.status_code == 200
    body = res.json()
    assert body["code"] == 401
    assert body["success"] is False
