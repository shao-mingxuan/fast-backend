"""
工具函数（JWT / 权限 / 分页 / 树构建 / 统一响应）
"""

import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from .db import db

# ========================
# 配置常量
# ========================
JWT_SECRET = os.getenv("JWT_SECRET", "nexus-admin-secret-key-2026")
JWT_ALGORITHM = "HS256"
JWT_EXPIRES_IN_SECONDS = 2 * 60 * 60  # 2h
REFRESH_EXPIRES_IN_SECONDS = 7 * 24 * 60 * 60  # 7d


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
    now = datetime.now(timezone.utc)
    payload = {
        "userId": user["id"],
        "username": user["username"],
        "role": user["role"],
        "iat": now,
        "exp": now + timedelta(seconds=JWT_EXPIRES_IN_SECONDS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def generate_refresh_token(user: dict) -> str:
    token = str(uuid.uuid4())
    db.refresh_tokens[token] = {
        "userId": user["id"],
        "username": user["username"],
        "createdAt": datetime.now(),
    }
    return token


def verify_token(token: str):
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except Exception:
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


def add_operation_log(operator: str, module: str, action: str, detail: str = "", method: str = "POST", url: str = ""):
    """写入一条操作日志，便于审计追踪状态流转操作"""
    db.operation_logs.insert(0, {
        "id": str(len(db.operation_logs) + 1),
        "module": module,
        "action": action,
        "operator": operator or "admin",
        "method": method,
        "url": url,
        "ip": "127.0.0.1",
        "status": "success",
        "detail": detail,
        "createdAt": now_str(),
    })


# ========================
# 分页 & 查询
# ========================

def paginate(items: list, current=1, pageSize=20, **filters) -> dict:
    filtered = list(items)

    for key, value in filters.items():
        if value is not None and value != "":
            matched = []
            for item in filtered:
                val = item.get(key)
                if isinstance(val, str):
                    if str(value) in val:
                        matched.append(item)
                elif val == value:
                    matched.append(item)
            filtered = matched

    current = int(current)
    page_size = int(pageSize)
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
