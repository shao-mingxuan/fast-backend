"""
认证依赖
"""

from fastapi import Header

from .utils import fail, verify_token


class AuthError(Exception):
    """认证失败异常，由全局处理器转换为统一响应格式"""

    def __init__(self, message: str = "未授权，请登录", code: int = 401) -> None:
        self.message = message
        self.code = code
        super().__init__(message)


def auth_required(authorization: str | None = Header(default=None)) -> dict:
    """校验 Authorization: Bearer <token>，返回 JWT 载荷"""
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError("未授权，请登录", 401)
    token = authorization.split(" ", 1)[1]
    decoded = verify_token(token)
    if not decoded:
        raise AuthError("Token 无效或已过期", 401)
    return decoded


def client_ip(request) -> str:
    return request.client.host if request.client else "127.0.0.1"


def auth_error_response(exc: AuthError) -> dict:
    return fail(exc.message, exc.code)
