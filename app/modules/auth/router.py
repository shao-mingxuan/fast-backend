"""
认证模块路由
POST /api/auth/login
POST /api/auth/logout
GET  /api/auth/user-info
POST /api/auth/refresh
"""

import bcrypt
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator

from app.common.db import db
from app.common.deps import auth_required, client_ip
from app.common.utils import (
    AUTH_SESSION_LOCK,
    fail,
    generate_refresh_token,
    generate_token,
    get_user_permissions,
    now_str,
    refresh_token_is_valid,
    revoke_user_sessions,
    success,
    trim_logs,
)

router = APIRouter()


class LoginPayload(BaseModel):
    username: str = Field(strict=True, min_length=1, max_length=128)
    password: str = Field(strict=True, min_length=1, max_length=72)

    @field_validator("username")
    @classmethod
    def nonblank_username(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("用户名不能为空")
        return value

    @field_validator("password")
    @classmethod
    def bcrypt_password_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码不能超过 72 字节")
        return value


class RefreshPayload(BaseModel):
    refreshToken: str = Field(strict=True, min_length=1, max_length=256)


def _without_password(user: dict) -> dict:
    return {k: v for k, v in user.items() if k != "password"}


@router.post("/login")
def login(request: Request, payload: LoginPayload):
    user = next((u for u in db.users if u["username"] == payload.username), None)
    try:
        password_matches = bool(user) and bcrypt.checkpw(payload.password.encode(), user["password"].encode())
    except (ValueError, TypeError):
        password_matches = False
    if not password_matches:
        return fail("用户名或密码错误", 401)

    if user.get("status") != "active":
        return fail("该账户已被禁用或锁定", 403)

    with AUTH_SESSION_LOCK:
        token = generate_token(user)
        refresh_token = generate_refresh_token(user)

    # 记录登录日志
    db.login_logs.insert(0, {
        "id": str(len(db.login_logs) + 1),
        "username": user["username"],
        "ip": client_ip(request),
        "location": "本地",
        "browser": "Chrome 120",
        "os": "macOS",
        "status": "success",
        "message": "登录成功",
        "createdAt": now_str(),
    })
    trim_logs(db.login_logs)

    user_info = _without_password(user)
    user_info["permissions"] = get_user_permissions(user["role"])

    return success({"token": token, "refreshToken": refresh_token, "userInfo": user_info})


@router.post("/logout")
def logout(request: Request, user: dict = Depends(auth_required)):
    revoke_user_sessions(user["userId"])
    db.operation_logs.insert(0, {
        "id": str(len(db.operation_logs) + 1),
        "module": "认证",
        "action": "登出",
        "operator": user["username"],
        "method": "POST",
        "url": "/api/auth/logout",
        "ip": client_ip(request),
        "status": "success",
        "detail": "",
        "createdAt": now_str(),
    })
    trim_logs(db.operation_logs)
    return success(None, "登出成功")


@router.get("/user-info")
def user_info(user: dict = Depends(auth_required)):
    record = next((u for u in db.users if u["id"] == user["userId"]), None)
    if not record:
        return fail("用户不存在", 404)
    info = _without_password(record)
    info["permissions"] = get_user_permissions(record["role"])
    return success(info)


@router.post("/refresh")
def refresh(payload: RefreshPayload):
    # Consume and rotate under one lock so concurrent refresh cannot replay a token.
    with AUTH_SESSION_LOCK:
        stored = db.refresh_tokens.pop(payload.refreshToken, None)
        if not stored or not refresh_token_is_valid(stored):
            return fail("Refresh Token 无效或已过期", 401)

        record = next((u for u in db.users if str(u["id"]) == str(stored["userId"])), None)
        if not record:
            return fail("用户不存在，请重新登录", 401)
        if record.get("status") != "active":
            return fail("该账户已被禁用或锁定", 403)

        new_token = generate_token(record)
        new_refresh_token = generate_refresh_token(record)

    return success({"token": new_token, "refreshToken": new_refresh_token})
