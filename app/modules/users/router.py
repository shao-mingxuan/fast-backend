"""
用户管理模块路由
GET    /api/users
GET    /api/users/:id
POST   /api/users
PUT    /api/users/:id
DELETE /api/users/:id
"""

from typing import Any, Dict, Optional
from uuid import uuid4

import bcrypt
from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator

from app.common.db import db
from app.common.deps import auth_required, client_ip
from app.common.utils import (
    AUTH_SESSION_LOCK, fail, get_user_permissions, now_str, paginate,
    revoke_user_sessions, success, today_str,
)

router = APIRouter()

# Keep the existing frontend form fields; never mass-assign identity or credentials.
USER_UPDATE_FIELDS = frozenset({
    "username", "nickname", "email", "phone", "role", "status", "departmentId", "avatar",
})


class PasswordPayload(BaseModel):
    password: str = Field(strict=True, min_length=1, max_length=72)

    @field_validator("password")
    @classmethod
    def bcrypt_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码不能超过 72 字节")
        return value


def _without_password(user: dict) -> dict:
    return {k: v for k, v in user.items() if k != "password"}


@router.get("")
def list_users(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    username: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    role: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    result = paginate(
        db.users,
        current=current or 1,
        pageSize=pageSize or 20,
        username=username,
        status=status,
        role=role,
    )
    result["list"] = [_without_password(u) for u in result["list"]]
    return success(result)


@router.get("/{user_id}")
def get_user(user_id: str, _user: dict = Depends(auth_required)):
    user = next((u for u in db.users if u["id"] == user_id), None)
    if not user:
        return fail("用户不存在", 404)
    return success(_without_password(user))


@router.post("")
def create_user(request: Request, payload: Dict[str, Any] = Body(default={}), current_user: dict = Depends(auth_required)):
    username = payload.get("username")
    if any(u["username"] == username for u in db.users):
        return fail("用户名已存在", 400)

    new_user = {
        "id": str(uuid4()),
        "username": username,
        "password": bcrypt.hashpw(b"123456", bcrypt.gensalt(rounds=10)).decode(),
        "nickname": payload.get("nickname"),
        "email": payload.get("email"),
        "phone": payload.get("phone"),
        "role": payload.get("role") or "viewer",
        "status": payload.get("status") or "active",
        "departmentId": payload.get("departmentId") or None,
        "avatar": "",
        "createdAt": today_str(),
    }
    db.users.insert(0, new_user)
    db.operation_logs.insert(0, {
        "id": str(len(db.operation_logs) + 1),
        "module": "用户管理",
        "action": "新增用户",
        "operator": current_user["username"],
        "method": "POST",
        "url": "/api/users",
        "ip": client_ip(request),
        "status": "success",
        "detail": f"新增用户: {username}",
        "createdAt": now_str(),
    })
    return success(_without_password(new_user), "新增用户成功")


@router.put("/{user_id}")
def update_user(user_id: str, request: Request, payload: Dict[str, Any] = Body(default={}), current_user: dict = Depends(auth_required)):
    with AUTH_SESSION_LOCK:
        idx = next((i for i, u in enumerate(db.users) if u["id"] == user_id), -1)
        if idx == -1:
            return fail("用户不存在", 404)

        update_data = {k: v for k, v in payload.items() if k in USER_UPDATE_FIELDS}
        old_user = db.users[idx]
        if "username" in update_data:
            username = update_data["username"]
            if not isinstance(username, str) or not username.strip():
                return fail("用户名不能为空", 422)
            if any(u["id"] != user_id and u["username"] == username for u in db.users):
                return fail("用户名已存在", 400)
        if "status" in update_data and update_data["status"] not in ("active", "inactive", "locked"):
            return fail("用户状态无效", 422)
        changed_identity = any(key in update_data and update_data[key] != old_user.get(key)
                               for key in ("role", "username"))
        disabled = old_user.get("status") == "active" and update_data.get("status", "active") != "active"
        if disabled or changed_identity:
            revoke_user_sessions(user_id)
        db.users[idx] = {**old_user, **update_data, "updatedAt": today_str()}

    db.operation_logs.insert(0, {
        "id": str(len(db.operation_logs) + 1),
        "module": "用户管理",
        "action": "编辑用户",
        "operator": current_user["username"],
        "method": "PUT",
        "url": f"/api/users/{user_id}",
        "ip": client_ip(request),
        "status": "success",
        "detail": f"编辑用户: {db.users[idx]['username']}",
        "createdAt": now_str(),
    })
    return success(_without_password(db.users[idx]), "更新用户成功")


@router.put("/{user_id}/password")
def change_password(user_id: str, request: Request, payload: PasswordPayload,
                    current_user: dict = Depends(auth_required)):
    # Credentials are deliberately excluded from ordinary profile updates.
    if current_user["role"] != "admin" and "user:write" not in get_user_permissions(current_user["role"]):
        return fail("无权限修改用户密码", 403)
    password_hash = bcrypt.hashpw(payload.password.encode(), bcrypt.gensalt(rounds=10)).decode()
    with AUTH_SESSION_LOCK:
        record = next((u for u in db.users if u["id"] == user_id), None)
        if record is None:
            return fail("用户不存在", 404)
        revoke_user_sessions(user_id)
        record["password"] = password_hash
        record["updatedAt"] = today_str()
    db.operation_logs.insert(0, {
        "id": str(len(db.operation_logs) + 1), "module": "用户管理", "action": "修改密码",
        "operator": current_user["username"], "method": "PUT", "url": f"/api/users/{user_id}/password",
        "ip": client_ip(request), "status": "success", "detail": f"修改用户密码: {record['username']}",
        "createdAt": now_str(),
    })
    return success(None, "修改密码成功")


@router.delete("/{user_id}")
def delete_user(user_id: str, request: Request, current_user: dict = Depends(auth_required)):
    with AUTH_SESSION_LOCK:
        idx = next((i for i, u in enumerate(db.users) if u["id"] == user_id), -1)
        if idx == -1:
            return fail("用户不存在", 404)
        revoke_user_sessions(user_id)
        deleted = db.users.pop(idx)
    db.operation_logs.insert(0, {
        "id": str(len(db.operation_logs) + 1),
        "module": "用户管理",
        "action": "删除用户",
        "operator": current_user["username"],
        "method": "DELETE",
        "url": f"/api/users/{user_id}",
        "ip": client_ip(request),
        "status": "success",
        "detail": f"删除用户: {deleted['username']}",
        "createdAt": now_str(),
    })
    return success(None, "删除用户成功")
