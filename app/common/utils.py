"""
工具函数（JWT / 权限 / 分页 / 树构建 / 统一响应）
"""

import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from threading import RLock

import jwt
from fastapi import HTTPException

from .db import db

# ========================
# 配置常量
# ========================
JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM = "HS256"
JWT_EXPIRES_IN_SECONDS = int(os.getenv("JWT_EXPIRES_IN_SECONDS", "7200"))
REFRESH_EXPIRES_IN_SECONDS = int(os.getenv("REFRESH_EXPIRES_IN_SECONDS", "604800"))
LOG_RETENTION_LIMIT = int(os.getenv("LOG_RETENTION_LIMIT", "5000"))
_DEVELOPMENT_SECRET = secrets.token_urlsafe(32)
AUTH_SESSION_LOCK = RLock()


def _auth_session_versions() -> dict[str, int]:
    """Resolve the DB collection on every access: load/rollback may replace it."""
    with AUTH_SESSION_LOCK:
        try:
            versions = db.auth_session_versions
        except AttributeError:
            # Older fake DBs and in-memory stores predate this safe, empty field.
            db.auth_session_versions = {}
            versions = db.auth_session_versions
        if not isinstance(versions, dict):
            raise RuntimeError("auth_session_versions 必须为字典")
        return versions


def validate_auth_config() -> None:
    """Fail closed by default; lifespan should call this before accepting traffic."""
    environment = os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "production")).lower()
    if environment not in {"development", "dev", "test", "local"}:
        if (len(JWT_SECRET.strip().encode()) < 32 or JWT_SECRET.strip() in {
            "nexus-admin-secret-key-2026", "change-me", "changeme", "secret",
        }):
            raise RuntimeError("生产环境必须配置至少 32 字节的非默认 JWT_SECRET")
    if JWT_EXPIRES_IN_SECONDS <= 0 or REFRESH_EXPIRES_IN_SECONDS <= 0:
        raise RuntimeError("Token 有效期必须为正整数秒")
    if LOG_RETENTION_LIMIT <= 0:
        raise RuntimeError("LOG_RETENTION_LIMIT 必须为正整数")


def _jwt_secret() -> str:
    validate_auth_config()
    return JWT_SECRET or _DEVELOPMENT_SECRET


# ========================
# 时间格式
# ========================

def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ========================
# JWT 相关
# ========================

def generate_token(user: dict) -> str:
    with AUTH_SESSION_LOCK:
        now = datetime.now(timezone.utc)
        payload = {
            "userId": str(user["id"]),
            "username": user["username"],
            "role": user["role"],
            "sessionVersion": _auth_session_versions().get(str(user["id"]), 0),
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": now + timedelta(seconds=JWT_EXPIRES_IN_SECONDS),
        }
        return jwt.encode(payload, _jwt_secret(), algorithm=JWT_ALGORITHM)


def generate_refresh_token(user: dict) -> str:
    validate_auth_config()
    with AUTH_SESSION_LOCK:
        token = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        db.refresh_tokens[token] = {
            "userId": str(user["id"]),
            "username": user["username"],
            "createdAt": now,
            "expiresAt": now + timedelta(seconds=REFRESH_EXPIRES_IN_SECONDS),
            "sessionVersion": _auth_session_versions().get(str(user["id"]), 0),
        }
        return token


def refresh_token_is_valid(stored: dict) -> bool:
    """Legacy records may omit expiresAt, but must have a valid creation time."""
    now = datetime.now(timezone.utc)
    created = stored.get("createdAt")
    if not isinstance(created, datetime):
        return False
    if created.tzinfo is None:
        # Previous versions recorded local naive datetime.now().
        created = created.astimezone(timezone.utc)
    expires = stored.get("expiresAt", created + timedelta(seconds=REFRESH_EXPIRES_IN_SECONDS))
    if not isinstance(expires, datetime):
        return False
    if expires.tzinfo is None:
        expires = expires.astimezone(timezone.utc)
    with AUTH_SESSION_LOCK:
        version = stored.get("sessionVersion", 0)
        return (created <= now < min(expires, created + timedelta(seconds=REFRESH_EXPIRES_IN_SECONDS))
                and type(version) is int
                and version == _auth_session_versions().get(str(stored.get("userId")), 0))


def revoke_user_sessions(user_id: str) -> None:
    """Logout revokes all access/refresh tokens for this user, including legacy JWTs."""
    with AUTH_SESSION_LOCK:
        user_id = str(user_id)
        _auth_session_versions()[user_id] = _auth_session_versions().get(user_id, 0) + 1
        for token, stored in list(db.refresh_tokens.items()):
            if str(stored.get("userId")) == user_id:
                db.refresh_tokens.pop(token, None)


def verify_token(token: str):
    try:
        payload = jwt.decode(token, _jwt_secret(), algorithms=[JWT_ALGORITHM],
                             options={"require": ["exp", "iat", "userId", "username", "role"]})
        user_id = payload.get("userId")
        if not isinstance(user_id, (str, int)) or isinstance(user_id, bool) or not str(user_id):
            return None
        with AUTH_SESSION_LOCK:
            version = payload.get("sessionVersion", 0)
            if type(version) is not int or version != _auth_session_versions().get(str(user_id), 0):
                return None
        return payload
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        return None


# ========================
# 权限相关
# ========================

def get_user_permissions(role: str) -> list:
    if role == "admin":
        return [p["code"] for p in db.permissions]
    role_record = next((r for r in db.roles if r["name"] == role), None)
    if role_record:
        return list(role_record.get("permissions") or [])
    return []


def trim_logs(logs: list) -> None:
    """Keep newest records; callers insert at the front."""
    del logs[max(1, LOG_RETENTION_LIMIT):]


def add_operation_log(operator: str, module: str, action: str, detail: str = "", method: str = "POST", url: str = "", ip: str | None = None, request=None):
    """写入有界操作日志；可选传入 Request 获取实际来源 IP，兼容原调用。"""
    if request is not None and request.client is not None:
        ip = request.client.host
    db.operation_logs.insert(0, {
        "id": str(len(db.operation_logs) + 1),
        "module": module,
        "action": action,
        "operator": operator or "admin",
        "method": method,
        "url": url,
        "ip": ip or "127.0.0.1",
        "status": "success",
        "detail": detail,
        "createdAt": now_str(),
    })
    trim_logs(db.operation_logs)


# ========================
# 分页 & 查询
# ========================

def paginate(items: list, current=1, pageSize=20, **filters) -> dict:
    def positive_integer(value, name: str) -> int:
        if (isinstance(value, bool) or not isinstance(value, (str, int))
                or isinstance(value, str) and not value.strip().isdecimal()):
            raise HTTPException(status_code=422, detail=f"{name} 必须为正整数")
        try:
            result = int(value)
        except (ValueError, TypeError):
            raise HTTPException(status_code=422, detail=f"{name} 必须为正整数") from None
        if result <= 0:
            raise HTTPException(status_code=422, detail=f"{name} 必须为正整数")
        return result

    current = positive_integer(current, "current")
    page_size = positive_integer(pageSize, "pageSize")
    if page_size > 200:
        raise HTTPException(status_code=422, detail="pageSize 不能超过 200")
    filtered = list(items)

    for key, value in filters.items():
        if value is not None and value != "":
            matched = []
            for item in filtered:
                val = item.get(key)
                if key in {"status", "role", "ext"}:
                    if val == value:
                        matched.append(item)
                elif isinstance(val, str):
                    if str(value) in val:
                        matched.append(item)
                elif val == value:
                    matched.append(item)
            filtered = matched

    start = (current - 1) * page_size
    end = start + page_size

    return {
        "list": filtered[start:end],
        "total": len(filtered),
        "current": current,
        "pageSize": page_size,
    }


# ========================
# 树形构建
# ========================

def build_dept_tree(departments: list, parent_id=None) -> list:
    children = [d for d in departments if d["parentId"] == parent_id]
    children.sort(key=lambda d: d.get("sort", 0))
    return [{**d, "children": build_dept_tree(departments, d["id"])} for d in children]


def build_menu_tree(menus: list, parent_id=None) -> list:
    result = []
    children = [m for m in menus if m["parentId"] == parent_id]
    children.sort(key=lambda m: m.get("sort", 0))
    for m in children:
        sub = build_menu_tree(menus, m["id"])
        node = {**m}
        if sub:
            node["children"] = sub
        result.append(node)
    return result


# ========================
# 统一响应格式
# ========================

def success(data=None, message: str = "操作成功") -> dict:
    return {"code": 200, "success": True, "data": data, "message": message}


def fail(message: str = "操作失败", code: int = 400) -> dict:
    return {"code": code, "success": False, "data": None, "message": message}
