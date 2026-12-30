"""
认证依赖
"""

from fastapi import Header

from .db import db
from .utils import fail, verify_token


class AuthError(Exception):
    """认证失败异常，由全局处理器转换为统一响应格式"""

    def __init__(self, message: str = "未授权，请登录", code: int = 401) -> None:
        self.message = message
        self.code = code
        super().__init__(message)


def get_active_user(payload: dict) -> dict:
    """Never trust token role/status after account deletion or administrative changes."""
    user = next((u for u in db.users if str(u["id"]) == str(payload.get("userId"))), None)
    if user is None:
        raise AuthError("用户不存在，请重新登录", 401)
    if user.get("status") != "active":
        raise AuthError("该账户已被禁用或锁定", 403)
    return user


def auth_required(authorization: str | None = Header(default=None)) -> dict:
    """校验 Authorization 和实时账户状态，保留路由需要的 JWT 载荷格式。"""
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError("未授权，请登录", 401)
    token = authorization.split(" ", 1)[1]
    decoded = verify_token(token)
    if not decoded:
        raise AuthError("Token 无效或已过期", 401)
    user = get_active_user(decoded)
    return {**decoded, "userId": str(user["id"]), "username": user["username"], "role": user["role"]}


def client_ip(request) -> str:
    return request.client.host if request.client else "127.0.0.1"


def auth_error_response(exc: AuthError) -> dict:
    return fail(exc.message, exc.code)
