"""
认证模块路由
POST /api/auth/login
POST /api/auth/logout
GET  /api/auth/user-info
POST /api/auth/refresh
"""

from typing import Any, Dict

import bcrypt
from fastapi import APIRouter, Body, Depends, Request

from app.common.db import db
from app.common.deps import auth_required, client_ip
from app.common.utils import (
    fail,
    generate_refresh_token,
    generate_token,
    get_user_permissions,
    now_str,
    success,
)

router = APIRouter()


def _without_password(user: dict) -> dict:
    return {k: v for k, v in user.items() if k != "password"}


@router.post("/login")
def login(request: Request, payload: Dict[str, Any] = Body(default={})):
    username = payload.get("username")
    password = payload.get("password") or ""

    user = next((u for u in db.users if u["username"] == username), None)
    if not user or not bcrypt.checkpw(password.encode(), user["password"].encode()):
        return fail("用户名或密码错误", 401)

    if user["status"] != "active":
        return fail("该账户已被禁用或锁定", 403)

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

    user_info = _without_password(user)
    user_info["permissions"] = get_user_permissions(user["role"])

    return success({"token": token, "refreshToken": refresh_token, "userInfo": user_info})


@router.post("/logout")
def logout(request: Request, user: dict = Depends(auth_required)):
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
def refresh(payload: Dict[str, Any] = Body(default={})):
    refresh_token = payload.get("refreshToken")
    stored = db.refresh_tokens.get(refresh_token) if refresh_token else None
    if not stored:
        return fail("Refresh Token 无效", 401)

    record = next((u for u in db.users if u["id"] == stored["userId"]), None)
    if not record:
        return fail("用户不存在", 404)

    new_token = generate_token(record)
    db.refresh_tokens.pop(refresh_token, None)
    new_refresh_token = generate_refresh_token(record)

    return success({"token": new_token, "refreshToken": new_refresh_token})
