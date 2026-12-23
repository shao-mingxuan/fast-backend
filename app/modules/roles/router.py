"""
角色管理模块路由
GET    /api/system/roles
POST   /api/system/roles
PUT    /api/system/roles/:id
DELETE /api/system/roles/:id
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import add_operation_log, fail, paginate, success, today_str

router = APIRouter()

LEVEL_NAMES = {1: "L1 决策层", 2: "L2 管理层", 3: "L3 执行层", 4: "L4 服务层", 5: "L5 外部协作者"}


@router.get("")
def list_roles(
    current: Optional[str] = Query(default=None),
    pageSize: Optional[str] = Query(default=None),
    _user: dict = Depends(auth_required),
):
    if current and pageSize:
        return success(paginate(db.roles, current=current, pageSize=pageSize))
    return success(sorted(db.roles, key=lambda r: r.get("level", 99)))


@router.post("")
def create_role(payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    name = payload.get("name")
    if not name:
        return fail("请输入角色标识", 400)
    if any(r["name"] == name for r in db.roles):
        return fail("角色标识已存在", 400)
    level = int(payload.get("level") or 4)
    new_role = {
        "id": str(max([int(r["id"]) for r in db.roles] + [0]) + 1),
        "name": name,
        "label": payload.get("label") or name,
        "level": level,
        "levelName": LEVEL_NAMES.get(level, f"L{level}"),
        "dataScope": payload.get("dataScope") or "department",
        "description": payload.get("description") or "",
        "userCount": 0,
        "status": payload.get("status") or "active",
        "permissions": payload.get("permissions") or [],
        "createdAt": today_str(),
    }
    db.roles.append(new_role)
    add_operation_log(user.get("username", "admin"), "角色管理", "新增角色", f"角色「{new_role['label']}」")
    return success(new_role, "新增角色成功")


@router.put("/{role_id}")
def update_role(role_id: str, payload: Dict[str, Any] = Body(default={}), user: dict = Depends(auth_required)):
    idx = next((i for i, r in enumerate(db.roles) if r["id"] == role_id), -1)
    if idx == -1:
        return fail("角色不存在", 404)
    updated = {**db.roles[idx], **payload}
    if "level" in payload:
        level = int(payload["level"])
        updated["level"] = level
        updated["levelName"] = LEVEL_NAMES.get(level, f"L{level}")
    db.roles[idx] = updated
    add_operation_log(user.get("username", "admin"), "角色管理", "编辑角色", f"角色「{updated.get('label')}」")
    return success(db.roles[idx], "更新角色成功")


@router.delete("/{role_id}")
def delete_role(role_id: str, user: dict = Depends(auth_required)):
    idx = next((i for i, r in enumerate(db.roles) if r["id"] == role_id), -1)
    if idx == -1:
        return fail("角色不存在", 404)
    if db.roles[idx]["name"] == "admin":
        return fail("超级管理员角色不可删除", 400)
    if db.roles[idx].get("userCount", 0) > 0:
        return fail("该角色下仍有用户，请先调整用户角色", 400)
    role = db.roles.pop(idx)
    add_operation_log(user.get("username", "admin"), "角色管理", "删除角色", f"角色「{role['label']}」")
    return success(None, "删除角色成功")
